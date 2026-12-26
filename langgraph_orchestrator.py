"""Food Stori: a LangGraph orchestrator with four Swiggy sub agents. Live Swiggy data only.

    python langgraph_orchestrator.py                  talk to the agents in this terminal
    python langgraph_orchestrator.py login food       log in to Swiggy (or: instamart, dineout)
    python langgraph_orchestrator.py web              start the backend of the web app

The orchestrator sends each message to a sub agent in `swiggy_sub_agents.py`: food, instamart,
dineout or address. The server addresses come from Cursor's mcp.json.
An order is sent only after you approve its exact bill.
"""

from datetime import date
from typing import Any

from swiggy_sub_agents import (
    Carts,
    Charge,
    Conversation,
    Facts,
    Gateway,
    Rejected,
    Settings,
    Slot,
    Snapshot,
    SnapshotLine,
    rupees,
)

# ================================================================================================
# The bill to approve
# ================================================================================================

class SnapshotBuilder:
    def __init__(self, settings: Settings, gateway: Gateway, carts: Carts) -> None:
        self._settings, self._gateway, self._carts = settings, gateway, carts

    async def build(self, service: str, talk: Conversation, slot: Slot | None = None,
                    guests: int | None = None) -> Snapshot:
        if service == "dineout":
            snapshot = await self._table(slot, guests)
        else:
            snapshot = await self._order(service, talk)
        if snapshot.total_paise > self._settings.max_order_paise:
            raise Rejected(
                f"The total is {rupees(snapshot.total_paise)}, above your "
                f"{rupees(self._settings.max_order_paise)} limit per order."
            )
        return snapshot

    async def _order(self, service: str, talk: Conversation) -> Snapshot:
        cart = await self._carts.read(service, talk)
        if not cart.lines:
            raise Rejected("Your cart is empty.")
        if cart.problems:
            raise Rejected("Fix the cart first: " + " ".join(cart.problems))
        if cart.address_id != talk.address_id or not talk.address_line:
            raise Rejected("This cart is for a different address. Change the cart or the address.")
        if cart.total_paise is None:
            raise Rejected("Swiggy's total could not be read, so this cannot be ordered here.")
        options = await self._gateway.read(
            service, "get_payment_options",
            {"addressId": talk.address_id} if service == "food" else {},
        )
        if not (options.get("cod") or {}).get("available"):
            raise Rejected("Cash on delivery is not available for this cart. This app only "
                           "supports cash so far, so please pay for this one in the Swiggy app.")
        return Snapshot(
            service=service, merchant=cart.merchant, charges=cart.charges,
            lines=[SnapshotLine(name=x.name, detail=x.detail, quantity=x.quantity,
                                amount_paise=x.amount_paise) for x in cart.lines],
            total_paise=cart.total_paise, destination=talk.address_line,
            payment_method="Cash on delivery",
            tool="place_food_order" if service == "food" else "checkout",
            arguments={"addressId": talk.address_id, "paymentMethod": "Cash"},
        )

    async def _table(self, slot: Slot | None, guests: int | None) -> Snapshot:
        if slot is None or not guests or not 1 <= guests <= 20:
            raise Rejected("Choose a time and a party size from 1 to 20.")
        args: dict[str, Any] = {
            "restaurantId": slot.restaurant_id, "date": slot.date or date.today().isoformat(),
            "latitude": slot.latitude, "longitude": slot.longitude,
        }
        facts = Facts()
        facts.capture("get_available_slots",
                      await self._gateway.read("dineout", "get_available_slots", args), args)
        fresh = facts.get(slot.key)
        if not isinstance(fresh, Slot) or not fresh.available:
            raise Rejected("That time is no longer available. Please choose another.")
        if not fresh.free:
            raise Rejected("This deal needs an online payment, which this app does not support "
                           "yet. Choose a free booking or use the Swiggy app.")
        return Snapshot(
            service="dineout", merchant=slot.restaurant_name,
            lines=[SnapshotLine(name=f"Table for {guests}", detail=fresh.deal, quantity=1)],
            charges=[Charge(label="Booking fee", value="Free")], total_paise=0,
            destination=" at ".join(filter(None, [fresh.date, fresh.time])),
            payment_method="No payment to book",
            tool="book_table",
            arguments={
                "restaurantId": fresh.restaurant_id, "slotId": fresh.slot_id,
                "itemId": fresh.item_id, "reservationTime": fresh.reservation_time,
                "guestCount": guests, "latitude": fresh.latitude, "longitude": fresh.longitude,
            },
        )
