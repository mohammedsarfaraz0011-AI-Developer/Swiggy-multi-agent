"""Food Stori: a LangGraph orchestrator with four Swiggy sub agents. Live Swiggy data only.

    python langgraph_orchestrator.py                  talk to the agents in this terminal
    python langgraph_orchestrator.py login food       log in to Swiggy (or: instamart, dineout)
    python langgraph_orchestrator.py web              start the backend of the web app

The orchestrator sends each message to a sub agent in `swiggy_sub_agents.py`: food, instamart,
dineout or address. The server addresses come from Cursor's mcp.json.
An order is sent only after you approve its exact bill.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Protocol, TypedDict

import langsmith
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from swiggy_sub_agents import (
    SUB_AGENT_PROMPTS,
    Addresses,
    AgentName,
    AgentResult,
    AppError,
    Approval,
    Block,
    CardsBlock,
    CartBlock,
    Carts,
    Charge,
    Conversation,
    Facts,
    Gateway,
    Ledger,
    Rejected,
    Review,
    ReviewBlock,
    Settings,
    Slot,
    Snapshot,
    SnapshotLine,
    SwiggySubAgents,
    SwiggyUnavailable,
    Toolbox,
    ToolFailed,
    log,
    rupees,
    to_paise,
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


# ================================================================================================
# Checkout graph: approve, place once, settle
# ================================================================================================

# Refusals that Swiggy makes before creating an order. Any other failure counts as unclear.
_DEFINITE = ("out of stock", "closed", "minimum order", "not serviceable", "unserviceable",
             "sold out", "no longer available", "not available", "cart is empty", "invalid ",
             "missing ")
_UNCLEAR = "Swiggy did not confirm whether this went through. Check the Swiggy app before retrying."


@dataclass
class Purchase:
    service: str
    talk: Conversation
    slot: Slot | None = None
    guests: int | None = None


class CheckoutState(TypedDict, total=False):
    run_id: str
    approval_id: str
    ready: bool


class Checkout:
    def __init__(self, settings: Settings, gateway: Gateway, ledger: Ledger,
                 builder: SnapshotBuilder, reconcile_wait: float = 3) -> None:
        self._settings, self._gateway, self._ledger = settings, gateway, ledger
        self._builder, self._wait = builder, reconcile_wait
        self._purchases: dict[str, Purchase] = {}

        graph = StateGraph(CheckoutState)
        graph.add_node("prepare_review", self._prepare_review)
        graph.add_node("await_approval", self._await_approval)
        graph.add_node("revalidate", self._revalidate)
        graph.add_node("execute", self._execute)
        graph.add_edge(START, "prepare_review")
        graph.add_edge("prepare_review", "await_approval")
        graph.add_edge("await_approval", "revalidate")
        graph.add_conditional_edges(
            "revalidate", lambda s: "execute" if s["ready"] else "ended",
            {"execute": "execute", "ended": END},
        )
        graph.add_edge("execute", END)
        self._graph = graph.compile(checkpointer=InMemorySaver())

    # --- Called by the API ---

    async def start(self, purchase: Purchase) -> Review:
        unresolved = self._ledger.with_status("EXECUTING", "UNKNOWN", server=purchase.service)
        if unresolved:
            raise Rejected("An earlier order here has an unclear result. Check the Swiggy app and "
                           "tell me what happened before ordering again.")
        run_id = uuid.uuid4().hex
        self._purchases[run_id] = purchase
        state = await self._run({"run_id": run_id}, run_id)
        return self.review(state["approval_id"])

    def review(self, approval_id: str) -> Review:
        a = self._ledger.get(approval_id)
        fields = a.snapshot.model_dump(exclude={"tool", "arguments"})
        return Review(
            approval_id=a.approval_id, snapshot_hash=a.snapshot_hash, status=a.status,
            expires_at=a.expires_at, order_id=a.order_id, detail=a.detail,
            can_place=self._settings.transactions_enabled, **fields,
        )

    async def approve(self, approval_id: str, snapshot_hash: str) -> Review:
        """The only path to an order. Returns the outcome, or a new review if things changed."""
        a = self._ledger.get(approval_id)
        if not self._settings.transactions_enabled:
            raise Rejected("Real orders are switched off. Set TRANSACTIONS_ENABLED=true in .env "
                           "and restart the backend.")
        if a.snapshot_hash != snapshot_hash:
            raise Rejected("This review does not match. Please open a new one.")
        if a.status != "PENDING":
            return self.review(approval_id)  # A late click sees the real outcome.
        if a.run_id not in self._purchases:
            raise Rejected("This review is no longer open. Please open a new one.")
        if not self._ledger.move(approval_id, "PENDING", "APPROVED"):
            return self.review(approval_id)  # Another click won, or it just expired.
        await self._run(Command(resume=True), a.run_id)
        purchase = self._purchases.pop(a.run_id)
        if self._ledger.get(approval_id).status == "SUPERSEDED":
            return await self.start(purchase)
        return self.review(approval_id)

    def reject(self, approval_id: str) -> Review:
        self._purchases.pop(self._ledger.get(approval_id).run_id, None)
        self._ledger.move(approval_id, "PENDING", "REJECTED")
        return self.review(approval_id)

    def resolve(self, approval_id: str, placed: bool) -> Review:
        """The owner checked the Swiggy app and says what happened to an unclear order."""
        self._ledger.move(approval_id, "UNKNOWN", "SUCCEEDED" if placed else "FAILED",
                          detail="You confirmed this in the Swiggy app." if placed
                          else "You confirmed that no order was placed.")
        return self.review(approval_id)

    def unresolved(self) -> list[Review]:
        return [self.review(a.approval_id) for a in self._ledger.with_status("UNKNOWN")]

    async def recover(self) -> None:
        """After a restart: close open reviews, and look up orders that were in flight."""
        self._ledger.expire_open()
        for a in self._ledger.with_status("EXECUTING"):
            await self._reconcile(a.approval_id)

    @staticmethod
    def _config(run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}, "callbacks": []}

    async def _run(self, value: Any, run_id: str) -> dict[str, Any]:
        """A checkout is never traced, even when it starts inside a traced chat."""
        with langsmith.tracing_context(enabled=False):
            return await self._graph.ainvoke(value, self._config(run_id))

    async def _build(self, run_id: str):
        p = self._purchases[run_id]
        return await self._builder.build(p.service, p.talk, p.slot, p.guests)

    # --- Graph nodes ---

    async def _prepare_review(self, state: CheckoutState) -> CheckoutState:
        purchase = self._purchases[state["run_id"]]
        snapshot = await self._build(state["run_id"])
        self._ledger.supersede_open(purchase.service)
        approval = self._ledger.create(state["run_id"], purchase.talk.thread_id, snapshot)
        return {"approval_id": approval.approval_id}

    def _await_approval(self, _state: CheckoutState) -> CheckoutState:
        interrupt("waiting for the Approve button")
        return {}

    async def _revalidate(self, state: CheckoutState) -> CheckoutState:
        """Trust the ledger, not the resume value, and re-read everything from Swiggy."""
        a = self._ledger.get(state["approval_id"])
        if a.status != "APPROVED":
            return {"ready": False}
        try:
            snapshot = await self._build(a.run_id)
            known = await self._active_orders(a) if a.server != "dineout" else {}
        except AppError as exc:
            self._ledger.move(a.approval_id, "APPROVED", "FAILED",
                              detail=f"Nothing was ordered. {exc}")
            return {"ready": False}
        if snapshot.digest() != a.snapshot_hash:
            self._ledger.move(a.approval_id, "APPROVED", "SUPERSEDED")
            return {"ready": False}
        self._ledger.save_known_orders(a.approval_id, list(known))
        return {"ready": True}

    async def _execute(self, state: CheckoutState) -> CheckoutState:
        approval_id = state["approval_id"]
        if not self._ledger.move(approval_id, "APPROVED", "EXECUTING"):
            if self._ledger.get(approval_id).status == "EXECUTING":
                await self._reconcile(approval_id)
            return {}
        try:
            data = await self._gateway.transact(approval_id)
        except ToolFailed as exc:
            if any(text in str(exc).lower() for text in _DEFINITE):
                self._ledger.move(approval_id, "EXECUTING", "FAILED", detail=str(exc))
            else:
                await self._reconcile(approval_id)
        except SwiggyUnavailable:
            await self._reconcile(approval_id)
        except AppError as exc:  # Our own policy stopped it before anything was sent.
            self._ledger.move(approval_id, "EXECUTING", "FAILED", detail=str(exc))
        except Exception as exc:
            log.error("placement raised %s", type(exc).__name__)
            await self._reconcile(approval_id)
        else:
            await self._settle(approval_id, data)
        return {}

    async def _settle(self, approval_id: str, data: dict[str, Any]) -> None:
        """Claim success only when Swiggy clearly says so."""
        orders = data.get("orders")
        entries = orders if isinstance(orders, list) else [data]
        ids = [str(e["orderId"]) for e in entries if e.get("orderId")]
        states = " ".join(str(e.get("status") or "") for e in entries).upper()
        doubtful = any(w in states for w in ("PENDING", "FAIL", "CANCEL", "REJECT", "ERROR"))
        complete = len(ids) == len(entries) and data.get("allSucceeded", True)
        if ids and complete and not doubtful:
            a = self._ledger.get(approval_id)
            charged = to_paise(data.get("totalAmount", data.get("cartTotal")))
            differs = a.server != "dineout" and charged not in (None, a.total_paise)
            self._ledger.move(
                approval_id, "EXECUTING", "SUCCEEDED", order_id=", ".join(ids),
                detail="Swiggy reports a different total from the one you approved. "
                       "Check the Swiggy app." if differs else None,
            )
        elif ids:
            self._ledger.move(approval_id, "EXECUTING", "UNKNOWN", order_id=", ".join(ids),
                              detail="Only part of this order may have gone through. " + _UNCLEAR)
        else:
            await self._reconcile(approval_id)

    async def _active_orders(self, a: Approval) -> dict[str, int | None]:
        """Order IDs and totals from Swiggy. Food is limited to the same restaurant."""
        if a.server == "food":
            data = await self._gateway.read(
                "food", "get_food_orders",
                {"addressId": a.arguments["addressId"], "orderCount": 15})
            return {str(o["orderId"]): to_paise(o.get("orderTotal"))
                    for o in data.get("orders") or []
                    if o.get("restaurantName") == a.snapshot.merchant}
        data = await self._gateway.read("instamart", "get_orders", {"count": 20})
        return {str(o["orderId"]): to_paise(o.get("totalAmount"))
                for o in data.get("orders") or []}

    async def _reconcile(self, approval_id: str) -> None:
        """Look for the order. Never place it again, and never treat absence as proof."""
        a = self._ledger.get(approval_id)
        if a.server != "dineout" and a.known_orders is not None:
            await asyncio.sleep(self._wait)
            try:
                found = await self._active_orders(a)
            except AppError:
                found = {}
            new = [i for i, total in found.items()
                   if i not in a.known_orders and total == a.total_paise]
            if len(new) == 1:
                self._ledger.move(approval_id, "EXECUTING", "SUCCEEDED", order_id=new[0],
                                  detail="Found in your Swiggy order history.")
                return
        self._ledger.move(approval_id, "EXECUTING", "UNKNOWN", detail=_UNCLEAR)


# ================================================================================================
# LangGraph orchestrator
# ================================================================================================

class Task(BaseModel):
    domain: AgentName
    instruction: str = Field(description="The user's request for this service, in their own words. "
                             "Never turn a wish such as 'I need milk' into an order.")


class RouteDecision(BaseModel):
    tasks: list[Task] = Field(description="At most 2, in order. Empty if replying directly.")
    reply: str | None = Field(
        description="A clarifying question or a short direct answer. Null when there are tasks."
    )


ORCHESTRATOR_PROMPT = """You route messages for an app that uses Swiggy.
Services:
- food: restaurant meals delivered now.
- instamart: groceries and household items, including raw ingredients such as sabzi, doodh or atta.
- dineout: booking a table to eat at a restaurant.
- address: listing, adding, changing or deleting the user's saved delivery addresses.
Rules:
- Fill in either tasks or reply, never both. Clear requests need no confirmation from you.
- If one request could mean two services, return no tasks and ask one short question in reply.
  "Italian for two" could be delivery or a table, so ask.
- Booking or reserving a table is always dineout. Asking for delivery is always food.
- Finding, wanting or ordering a named dish is food. Do not ask whether they want a table instead.
- If the user clearly asks for two separate things, return two tasks and a null reply. Several
  items from one service are one task.
- "Place the order", "yes", "check out" and "pay" are a task for the active service, which opens a
  review for the user to approve. If no service is active, ask which one.
- Event tickets, scheduled orders and cancellations are not supported. For cancellations only, say
  to use the Swiggy app.
- For greetings or general questions, reply briefly and say what you can do.
- Users may write in Hinglish. Reply in English.

The active service right now is: {active}.
When a service is active, treat short or incomplete messages as a follow-up for it and return a
task. Examples: "yes", "make it two", "show my cart", "cheaper ones", "9 pm instead". Do not ask
which service they mean. Change service when the message names something the active service does not
offer: a cooked dish such as biryani is always food, and milk is always instamart."""


class Assistant(Protocol):
    async def route(self, history: list[AnyMessage], active: str | None) -> RouteDecision: ...

    async def act(self, history: list[AnyMessage], instruction: str,
                  toolbox: Toolbox) -> AgentResult: ...


class OpenAIAssistant(SwiggySubAgents):
    """The sub agents, plus the call that decides which of them gets a message."""

    async def route(self, history: list[AnyMessage], active: str | None) -> RouteDecision:
        prompt = SystemMessage(ORCHESTRATOR_PROMPT.format(active=active or "none yet"))
        router = self._model.with_structured_output(RouteDecision)
        return await router.ainvoke([prompt, *history])


HISTORY = 10
MAX_CARDS_SHOWN = 12
_NAMES = {"food": "Food", "instamart": "Instamart", "dineout": "Dineout",
          "address": "your saved addresses"}
_TITLES = {"restaurant": "Restaurants", "dish": "Dishes", "product": "Groceries",
           "venue": "Places to eat out", "slot": "Table times"}


class AssistantState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    active_domain: str | None
    pending_tasks: list[dict[str, Any]]


class LangGraphOrchestrator:
    def __init__(self, assistant: Assistant, gateway: Gateway, carts: Carts,
                 checkout: Checkout, addresses: Addresses,
                 tracing: "Tracing | None" = None) -> None:
        self._assistant, self._gateway, self._tracing = assistant, gateway, tracing
        self._carts, self._checkout, self._addresses = carts, checkout, addresses
        self._talks: dict[str, Conversation] = {}

        graph = StateGraph(AssistantState)
        agents = {name: f"{name}_agent" for name in SUB_AGENT_PROMPTS}
        graph.add_node("orchestrator", self._route)
        for node in agents.values():
            graph.add_node(node, self._sub_agent)
        graph.add_edge(START, "orchestrator")
        for node in ("orchestrator", *agents.values()):
            graph.add_conditional_edges(
                node, lambda s: s["pending_tasks"][0]["domain"] if s["pending_tasks"] else END,
                {**agents, END: END},
            )
        self._graph = graph.compile(checkpointer=InMemorySaver())

    def talk(self, thread_id: str) -> Conversation:
        return self._talks.setdefault(thread_id, Conversation(thread_id))

    async def stream(self, thread_id: str, text: str):
        """Yield progress and answers as dictionaries."""
        self.talk(thread_id)
        state = {"messages": [HumanMessage(text)], "pending_tasks": []}
        config = {"configurable": {"thread_id": thread_id}, "run_name": "food_stori",
                  "metadata": {"thread_id": thread_id}}
        if self._tracing:
            config["callbacks"] = [self._tracing.tracer()]
        with langsmith.tracing_context(enabled=self._tracing is not None):
            async for event in self._graph.astream(state, config, stream_mode="custom"):
                yield event

    async def _route(self, state: AssistantState) -> AssistantState:
        write = get_stream_writer()
        write({"type": "progress", "text": "Reading your message"})
        decision = await self._assistant.route(state["messages"][-HISTORY:],
                                               state.get("active_domain"))
        tasks = [t.model_dump() for t in decision.tasks[:2]]
        if len(tasks) == 1:
            # The router may reword "I need milk" as "Order milk". Keep the user's own words.
            tasks[0]["instruction"] = state["messages"][-1].text
        if tasks:
            return {"pending_tasks": tasks}
        reply = decision.reply or "I can help with food, groceries or booking a table."
        write({"type": "answer", "message": reply, "blocks": []})
        return {"messages": [AIMessage(reply)], "pending_tasks": []}

    async def _sub_agent(self, state: AssistantState, config: RunnableConfig) -> AssistantState:
        write = get_stream_writer()
        task, *rest = [Task(**t) for t in state["pending_tasks"]]
        talk = self.talk(config["configurable"]["thread_id"])
        write({"type": "progress", "text": f"Checking {_NAMES[task.domain]}"})
        try:
            if task.domain in ("food", "instamart") and not talk.address_id:
                raise AppError("Choose a delivery address at the top first, then ask me again.")
            toolbox = Toolbox(task.domain, talk, self._gateway, self._carts, self._addresses)
            result = await self._assistant.act(state["messages"][-HISTORY:], task.instruction,
                                               toolbox)
            message, blocks = result.message, toolbox.blocks
            try:
                blocks = blocks + await self._blocks(task.domain, talk, result, toolbox)
            except AppError as exc:
                message = str(exc)
        except AppError as exc:
            message, blocks = str(exc), []
        write({"type": "answer", "message": message,
               "blocks": [b.model_dump() for b in blocks]})
        return {"messages": [AIMessage(message)], "active_domain": task.domain,
                "pending_tasks": [t.model_dump() for t in rest]}

    async def _blocks(self, domain: str, talk: Conversation, result: AgentResult,
                      toolbox: Toolbox) -> list[Block]:
        """Join the model's keys with facts from Swiggy. Unknown keys are dropped."""
        if domain == "address":
            return []
        cards = [c for k in dict.fromkeys(result.selected_keys) if (c := talk.facts.get(k))]
        if not cards:
            # The model sometimes describes the times it found without selecting them.
            cards = list(toolbox.slots)
        blocks: list[Block] = []
        for kind, title in _TITLES.items():
            if group := [c for c in cards if c.kind == kind][:MAX_CARDS_SHOWN]:
                blocks.append(CardsBlock(service=domain, title=title, cards=group,
                                         guests=result.guests, day=_day(result.day)))
        has_cart = any(b.type in ("cart", "confirm") for b in toolbox.blocks)
        if domain != "dineout" and result.show_cart and not has_cart:
            blocks.append(CartBlock(cart=await self._carts.read(domain, talk)))
        if result.checkout_requested and not any(b.type == "confirm" for b in toolbox.blocks):
            if domain != "dineout":
                review = await self._checkout.start(Purchase(domain, talk))
                blocks.append(ReviewBlock(review=review))
            else:
                slots = [c for c in cards if isinstance(c, Slot)]
                if len(slots) == 1 and result.guests:
                    review = await self._checkout.start(
                        Purchase(domain, talk, slots[0], result.guests))
                    blocks.append(ReviewBlock(review=review))
        return blocks


def _day(text: str | None) -> str | None:
    """The date the user asked for, if the model gave a real one that is not in the past."""
    try:
        day = date.fromisoformat(text or "")
    except ValueError:
        return None
    return day.isoformat() if day >= date.today() else None
