"""Test doubles only: an in-process Swiggy and a keyword model. The app never imports this file."""

import re
import time
from datetime import date, datetime, timedelta
from typing import Any

from fastmcp import FastMCP
from fastmcp.tools import ToolResult
from langchain_core.messages import AnyMessage
from pydantic import BaseModel

from langgraph_orchestrator import RouteDecision, Task
from swiggy_sub_agents import AgentResult, Dish, Toolbox, Venue

ADDRESSES = [
    {"id": "addr_home", "addressLine": "Flat 12, Sample Residency, Banjara Hills, Hyderabad",
     "phoneNumber": "****0000", "addressCategory": "Home", "addressTag": "Home"},
    {"id": "addr_work", "addressLine": "Floor 3, Example Towers, HITEC City, Hyderabad",
     "phoneNumber": "****0000", "addressCategory": "Work", "addressTag": "Work"},
]
RESTAURANTS = [
    ("r1", "Sample Biryani House", ["Biryani", "Hyderabadi"], 4.4, "₹400 for two", 2.1, 28, "OPEN"),
    ("r2", "Example Dosa Corner", ["South Indian"], 4.2, "₹200 for two", 1.3, 22, "OPEN"),
    ("r3", "Placeholder Pizza Co", ["Pizza", "Italian"], 4.0, "₹500 for two", 3.4, 35, "CLOSED"),
]
MENU = {
    "r1": [("d1", "Chicken Dum Biryani", 249, False, True),
           ("d2", "Veg Dum Biryani", 199, True, False),
           ("d3", "Mirchi Ka Salan", 60, True, False),
           ("d4", "Family Biryani Bucket", 899, False, False)],
    "r2": [("d5", "Masala Dosa", 95, True, False), ("d6", "Idli Sambar", 60, True, False)],
    "r3": [("d7", "Margherita Pizza", 220, True, False)],
}
PRODUCTS = [
    ("milk", "Sample Toned Milk", "500 ml", 29, "s1", "k1"),
    ("milk", "Sample Toned Milk", "1 ltr", 56, "s2", "k2"),
    ("egg", "Example Farm Eggs", "6 pieces", 54, "s3", "k3"),
    ("bread", "Placeholder Wheat Bread", "400 g", 50, "s4", "k4"),
    ("banana", "Robusta Bananas", "6 pieces", 38, "s5", "k5"),
    ("curd", "Sample Curd", "400 g", 35, "s6", "k6"),
    ("rice", "Example Basmati Rice", "1 kg", 145, "s7", "k7"),
]
VENUES = [("v1", "Sample Trattoria", ["Italian"], "4.5", "₹1500 for two"),
          ("v2", "Example Rooftop Kitchen", ["Italian", "Continental"], "4.3", "₹1800 for two")]


class Variant(BaseModel):
    group_id: str
    variation_id: str


class FoodItem(BaseModel):
    menu_item_id: str
    quantity: int
    variants: list[Variant] | None = None
    variantsV2: list[Variant] | None = None  # noqa: N815 (Swiggy's own name)


class GroceryItem(BaseModel):
    spinId: str  # noqa: N815
    skuId: str  # noqa: N815
    quantity: int


class FakeSwiggy:
    """One pretend account. Tests can change prices, or make a placement call misbehave."""

    def __init__(self) -> None:
        self.addresses = [dict(a) for a in ADDRESSES]
        self.address_calls: list[str] = []
        self.food_restaurant: str | None = None
        self.food_items: list[FoodItem] = []
        self.grocery: list[GroceryItem] = []
        self.grocery_address: str | None = None
        self.orders: dict[str, list[dict[str, Any]]] = {"food": [], "instamart": [], "dineout": []}
        self.placements: list[str] = []
        self.surcharge = 0
        self.on_place: str = "ok"  # ok, lost (placed, reply lost), dead (not placed), closed
        self.servers = {"food": self._food(), "instamart": self._instamart(),
                        "dineout": self._dineout()}

    def _place(self, service: str, order: dict[str, Any], reply: dict[str, Any]) -> Any:
        self.placements.append(service)
        if self.on_place == "closed":
            return _fail("Restaurant is closed right now")
        if self.on_place != "dead":
            self.orders[service].insert(0, order)
            if service == "food":
                self.food_items = []
            elif service == "instamart":
                self.grocery = []
        if self.on_place in ("lost", "dead"):
            return _fail("upstream timeout")
        return reply

    # --- Food ---

    def _food_cart(self) -> dict[str, Any]:
        if not self.food_items:
            return {"data": {"items": []}, "addressId": "addr_home"}
        menu = {d[0]: d for d in MENU[self.food_restaurant]}
        items, subtotal = [], 0
        for x in self.food_items:
            full = any(v.variation_id == "full" for v in x.variants or [])
            price = (menu[x.menu_item_id][2] + (120 if full else 0)) * x.quantity
            subtotal += price
            items.append({
                "menu_item_id": x.menu_item_id, "name": menu[x.menu_item_id][1],
                "quantity": x.quantity, "subtotal": price, "total": price, "final_price": price,
                "in_stock": True,
                "variants": [{"group_id": v.group_id, "variation_id": v.variation_id,
                              "name": v.variation_id.title()} for v in x.variants or []],
            })
        taxes = 18 + self.surcharge
        name = next(r[1] for r in RESTAURANTS if r[0] == self.food_restaurant)
        return {"addressId": "addr_home", "data": {
            "restaurant": {"id": self.food_restaurant, "name": name}, "items": items,
            "pricing": {"item_total": subtotal, "delivery_charge": 25, "taxes_and_charges": taxes,
                        "to_pay": subtotal + 25 + taxes},
            "offers": {"coupon_applied": "SAMPLE50", "coupon_discount": 0}}}

    def _food(self) -> FastMCP:
        s = FastMCP("fake-food")

        @s.tool
        def get_addresses() -> dict:
            return {"addresses": self.addresses, "resolution": {
                "defaultAddressId": "addr_home", "resolutionSource": "ranked_saved_address"}}

        @s.tool
        def create_address(fullAddress: str, addressLine: str, addressLine2: str,  # noqa: N803
                           city: str, postalCode: str, addressCategory: str,  # noqa: N803
                           userName: str, userPhone: str, locality: str = "",  # noqa: N803
                           addressTag: str = "") -> dict:  # noqa: N803
            self.address_calls.append("create")
            new = f"addr_new{len(self.address_calls)}"
            self.addresses.append({"id": new, "addressLine": f"{fullAddress}, {city}",
                                   "addressTag": addressTag, "addressCategory": addressCategory})
            return {"addressId": new}

        @s.tool
        def delete_address(addressId: str) -> dict:  # noqa: N803
            self.address_calls.append("delete")
            self.addresses = [a for a in self.addresses if a["id"] != addressId]
            return {"success": True, "deleted": addressId}

        @s.tool
        def search_restaurants(query: str, addressId: str) -> dict:  # noqa: N803
            """Search restaurants by name or cuisine."""
            return {"query": query, "dishes": [], "restaurants": [
                {"id": i, "name": n, "cuisines": c, "avgRating": r, "costForTwo": cost,
                 "distanceKm": km, "deliveryTimeMinutes": m, "availabilityStatus": st}
                for i, n, c, r, cost, km, m, st in RESTAURANTS]}

        @s.tool
        def get_restaurant_menu(restaurantId: str, addressId: str) -> dict:  # noqa: N803
            """Browse a restaurant's menu."""
            name = next(r[1] for r in RESTAURANTS if r[0] == restaurantId)
            return {"restaurant": {"id": restaurantId, "name": name}, "categories": [
                {"title": "Recommended", "items": [
                    {"id": i, "name": n, "price": p, "isVeg": v, "inStock": 1, "hasVariants": h}
                    for i, n, p, v, h in MENU[restaurantId]]}]}

        @s.tool
        def search_menu(query: str, addressId: str,  # noqa: N803
                        restaurantIdOfAddedItem: str | None = None) -> dict:  # noqa: N803
            """Search dishes."""
            groups = [{"groupId": "size", "name": "Size", "variations": [
                {"id": "single", "name": "Single", "price": 0, "inStock": 1},
                {"id": "full", "name": "Full", "price": 120, "inStock": 1}]}]
            words = query.lower().split()
            return {"query": query, "items": [
                {"menu_item_id": i, "name": n, "price": p, "isVeg": v, "inStock": 1,
                 "restaurant_id": rid, "hasVariants": h,
                 **({"priceModel": "additive", "variations": [
                     {**x, "groupId": "size"} for x in groups[0]["variations"]]}
                    if h else {})}
                for rid, dishes in MENU.items() if restaurantIdOfAddedItem in (None, rid)
                for i, n, p, v, h in dishes if any(w in n.lower() for w in words)]}

        @s.tool
        def get_food_cart(addressId: str) -> dict:  # noqa: N803
            return self._food_cart() | {"addressId": addressId}

        @s.tool
        def update_food_cart(restaurantId: str, cartItems: list[FoodItem],  # noqa: N803
                             addressId: str | None = None,  # noqa: N803
                             restaurantName: str | None = None) -> dict:  # noqa: N803
            self.food_restaurant, self.food_items = restaurantId, cartItems
            return self._food_cart()

        @s.tool
        def flush_food_cart() -> dict:
            self.food_items = []
            return {"statusCode": 0, "success": True}

        @s.tool
        def get_payment_options(addressId: str | None = None) -> dict:  # noqa: N803
            return {"cod": {"available": True, "id": "Cash", "displayName": "Cash"},
                    "allMethods": []}

        @s.tool
        def get_food_orders(addressId: str, orderCount: int = 5) -> dict:  # noqa: N803
            return {"orders": self.orders["food"][:orderCount]}

        @s.tool
        def place_food_order(addressId: str, paymentMethod: str | None = None) -> Any:  # noqa: N803
            data = self._food_cart()["data"]
            order_id, name = f"MOCK-F{len(self.placements) + 1}", data["restaurant"]["name"]
            total = data["pricing"]["to_pay"]
            return self._place(
                "food",
                {"orderId": order_id, "restaurantName": name, "orderTotal": f"₹{total}",
                 "orderStatus": "CONFIRMED", "isActiveOrder": True},
                {"orderId": order_id, "status": "CONFIRMED", "normalizedStatus": "success",
                 "restaurantName": name, "totalAmount": total})

        @s.tool
        def brand_new_tool() -> dict:
            """Stands for a tool that Swiggy adds later. Policy must block it."""
            return {"ok": True}

        return s

    # --- Instamart ---

    def _grocery_cart(self) -> dict[str, Any]:
        if not self.grocery:
            return {"items": [], "cartAbsent": True}
        known = {p[4]: p for p in PRODUCTS}
        items, total = [], 0
        for x in self.grocery:
            _, name, pack, price, spin, sku = known[x.spinId]
            total += price * x.quantity
            items.append({"spinId": spin, "skuId": sku, "itemName": name, "itemVariant": pack,
                          "quantity": x.quantity, "isInStockAndAvailable": True, "maxQuantity": 6,
                          "mrp": price * x.quantity, "discountedFinalPrice": price * x.quantity})
        fee = 16 + self.surcharge
        return {"selectedAddress": self.grocery_address, "items": items, "billBreakdown": {
            "lineItems": [{"label": "Item Total", "value": f"₹{total}.00"},
                          {"label": "Handling Fee", "value": f"₹{fee}.00"}],
            "toPay": {"label": "To Pay", "value": f"₹{total + fee}"}}}

    def _instamart(self) -> FastMCP:
        s = FastMCP("fake-instamart")

        @s.tool
        def search_products(query: str, addressId: str) -> dict:  # noqa: N803
            """Search groceries."""
            return {"nextOffset": "", "products": [
                {"displayName": n, "brand": "", "variations": [
                    {"spinId": spin, "skuId": sku, "displayName": n, "quantityDescription": pack,
                     "price": {"mrp": p, "offerPrice": p}, "isInStockAndAvailable": True,
                     "maxQuantity": 6}]}
                for word, n, pack, p, spin, sku in PRODUCTS if word in query.lower()]}

        @s.tool
        def get_cart() -> dict:
            return self._grocery_cart()

        @s.tool
        def update_cart(items: list[GroceryItem],
                        selectedAddressId: str | None = None) -> dict:  # noqa: N803
            self.grocery, self.grocery_address = items, selectedAddressId
            return self._grocery_cart()

        @s.tool
        def clear_cart() -> dict:
            self.grocery = []
            return {"verified": True}

        @s.tool
        def get_payment_options() -> dict:
            return {"cod": {"available": True, "id": "Cash", "displayName": "Cash"},
                    "allMethods": []}

        @s.tool
        def get_orders(count: int = 10) -> dict:
            return {"orders": self.orders["instamart"][:count], "hasMore": False}

        @s.tool
        def checkout(addressId: str, paymentMethod: str | None = None) -> Any:  # noqa: N803
            total = int(self._grocery_cart()["billBreakdown"]["toPay"]["value"][1:])
            order_id = f"MOCK-I{len(self.placements) + 1}"
            return self._place(
                "instamart",
                {"orderId": order_id, "totalAmount": total, "status": "CONFIRMED",
                 "currentStatus": "Order confirmed", "isActive": True},
                {"orderId": order_id, "status": "CONFIRMED", "paymentMethod": "Cash",
                 "cartTotal": total})

        return s

    # --- Dineout ---

    def _dineout(self) -> FastMCP:
        s = FastMCP("fake-dineout")

        @s.tool
        def search_restaurants_dineout(query: str, latitude: float, longitude: float) -> dict:
            """Find places to book a table."""
            return {"latitude": latitude, "longitude": longitude, "total": 2, "offset": 0,
                    "restaurants": [
                        {"id": i, "name": n, "cuisine": c, "locality": "Jubilee Hills",
                         "area": "Hyderabad", "rating": {"value": r, "count": 100},
                         "costForTwo": cost, "distance": "2 km"} for i, n, c, r, cost in VENUES]}

        @s.tool
        def get_available_slots(restaurantId: str, date: str, latitude: float,  # noqa: N803
                                longitude: float) -> dict:
            """List table times from a date."""
            start, slots = datetime.fromisoformat(date), []
            for hour, deals in ((19, (True,)), (20, (True, False)), (21, (True,))):
                at = start + timedelta(hours=hour)
                slots.append({
                    "slotId": hour, "displayTime": f"{hour - 12}:00 PM", "slotGroupName": "Dinner",
                    "reservationTime": int(time.mktime(at.timetuple())), "availableInventory": 4,
                    "dateStr": at.date().isoformat(),
                    "deals": [{"itemId": f"{restaurantId}-{hour}{int(free)}", "ticketId": "1",
                               "slotId": hour, "isFree": free, "bookingPrice": 0 if free else 200,
                               "title": "Free table booking" if free else "Prepaid 30% off",
                               "availableInventory": 4} for free in deals]})
            return {"slots": slots, "restaurantId": restaurantId, "date": date,
                    "restaurantName": next(v[1] for v in VENUES if v[0] == restaurantId),
                    "latitude": latitude, "longitude": longitude}

        @s.tool
        def book_table(restaurantId: str, slotId: int, itemId: str,  # noqa: N803
                       reservationTime: int, guestCount: int,  # noqa: N803
                       latitude: float, longitude: float) -> Any:
            order_id = f"MOCK-D{len(self.placements) + 1}"
            reply = {"orderId": order_id, "status": "CONFIRMED", "guestCount": guestCount,
                     "reservationDate": date.today().isoformat()}
            return self._place("dineout", reply, reply)

        @s.tool
        def get_booking_status(orderId: str) -> dict:  # noqa: N803
            return next(o for o in self.orders["dineout"] if o["orderId"] == orderId)

        return s


def _fail(message: str) -> ToolResult:
    return ToolResult(structured_content={"success": False, "error": {"message": message}})


_WORDS = {
    "dineout": ("table", "book", "dine", "reserv"),
    "instamart": ("milk", "egg", "bread", "banana", "grocer", "instamart", "curd", "rice"),
    "food": ("biryani", "dosa", "pizza", "food", "hungry", "dinner", "lunch", "restaurant", "eat"),
}
_CHECKOUT = ("checkout", "check out", "place it", "place the order", "pay", "proceed")


class KeywordAssistant:
    async def route(self, history: list[AnyMessage], active: str | None) -> RouteDecision:
        text = history[-1].text.lower()
        domain = next((d for d, words in _WORDS.items() if any(w in text for w in words)), None)
        if not domain and active and ("cart" in text or any(w in text for w in _CHECKOUT)):
            domain = active
        if domain:
            return RouteDecision(tasks=[Task(domain=domain, instruction=history[-1].text)],
                                 reply=None)
        return RouteDecision(tasks=[], reply="I can find food, groceries or a table. What would "
                                             "you like?")

    async def act(self, history: list[AnyMessage], instruction: str,
                  toolbox: Toolbox) -> AgentResult:
        text = instruction.lower()
        done = AgentResult(message="", selected_keys=[], show_cart=False,
                           checkout_requested=False, guests=None)
        if any(w in text for w in _CHECKOUT):
            return done.model_copy(update={
                "message": "Here is your review. Nothing is ordered until you approve it.",
                "checkout_requested": True})
        if "cart" in text:
            return done.model_copy(update={"message": "Here is your cart.", "show_cart": True})
        if toolbox.domain == "dineout":
            cards = await toolbox.read("search_restaurants_dineout", {
                "query": "Italian", "latitude": 17.4326, "longitude": 78.4071})
            cards = [c for c in cards if isinstance(c, Venue)]
            party = re.search(r"\bfor (\d+)", text)
            return done.model_copy(update={
                "message": "These places take bookings. Pick one to see its times.",
                "selected_keys": [c.key for c in cards],
                "guests": int(party[1]) if party else 2})
        if toolbox.domain == "food":
            cards = await toolbox.read("search_restaurants", {"query": instruction})
            return done.model_copy(update={
                "message": "These places are open near you. Open a menu to pick a dish.",
                "selected_keys": [c.key for c in cards if not isinstance(c, Dish)]})
        cards = []
        for word in _WORDS["instamart"]:
            if word in text:
                cards += await toolbox.read("search_products", {"query": word})
        return done.model_copy(update={"message": "Choose the pack you want.",
                                       "selected_keys": [c.key for c in cards]})
