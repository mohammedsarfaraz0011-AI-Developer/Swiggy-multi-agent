"""The four Swiggy sub agents: food, instamart, dineout and address.

This file holds the MCP client, the tool policy, the tools, the system prompts and the agents.
`langgraph_orchestrator.py` decides which agent answers, and owns checkout, the web API and the
terminal. No sub agent can place an order.
"""

import asyncio
import hashlib
import json
import logging
import random
import re
import sqlite3
import time
import uuid
import warnings
from collections.abc import Callable
from contextlib import closing
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport
from langchain_core._api import LangChainBetaWarning
from mcp.client.oauth import BrowserAuth, FileOAuthStore
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# ================================================================================================
# Settings
# ================================================================================================

PROJECT_ROOT = Path(__file__).resolve().parent
log = logging.getLogger("swiggy")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4.1-mini"
    cursor_mcp_file: Path = Path.home() / ".cursor" / "mcp.json"
    transactions_enabled: bool = False
    max_order_paise: int = 50_000
    web_origin: str = "http://127.0.0.1:3000"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    ledger_path: Path = PROJECT_ROOT / "ledger.sqlite3"
    # LangSmith tracing starts when the key is set. LANGSMITH_TRACING=false turns it off.
    langsmith_api_key: SecretStr = SecretStr("")
    langsmith_tracing: bool = True
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_agent_id: str = "swiggy-agent"
    langsmith_agent_environment: str = "local"


def load_settings() -> Settings:
    """Load `.env` into the environment, then read the settings from it."""
    load_dotenv(PROJECT_ROOT / ".env")
    return Settings()


# ================================================================================================
# Errors
# ================================================================================================

class AppError(Exception):
    """Base class. The message is written for the user."""


class LoginRequired(AppError):
    pass


class SwiggyUnavailable(AppError):
    """Swiggy did not give a usable answer. For a placement call, the outcome is unknown."""


class ToolFailed(AppError):
    """Swiggy answered, and said no."""


class ToolBlocked(AppError):
    """Our own policy refused the call."""


class Rejected(AppError):
    """The request is not valid in the current state."""


# ================================================================================================
# Money
# ================================================================================================

_AMOUNT = re.compile(r"^(?:₹|Rs\.?|INR)?\s*(\d+(?:,\d+)*(?:\.\d+)?)$", re.IGNORECASE)


def to_paise(value: Any) -> int | None:
    """Convert rupees, as a number or text like "₹1,145.50", to paise."""
    if isinstance(value, bool) or value is None:
        return None
    match = _AMOUNT.match(str(value).strip())
    if not match:
        return None
    rupees = Decimal(match[1].replace(",", ""))
    return int((rupees * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def rupees(paise: int) -> str:
    whole, part = divmod(paise, 100)
    return f"₹{whole:,}" + (f".{part:02d}" if part else "")


# ================================================================================================
# Typed models
# ================================================================================================

Service = Literal["food", "instamart", "dineout"]
AgentName = Literal["food", "instamart", "dineout", "address"]




class AgentResult(BaseModel):
    message: str = Field(description="One or two short sentences. No prices, ratings or links.")
    selected_keys: list[str] = Field(
        description="Keys of results to show, best first, copied exactly from tool results."
    )
    show_cart: bool = Field(description="True if the user asked to see the cart.")
    checkout_requested: bool = Field(
        description="True if the user wants to check out. This only opens a review."
    )
    guests: int | None = Field(description="Party size for a table, if the user gave one.")
    day: str | None = Field(None, description="Date the user asked a table for, as YYYY-MM-DD.")




class Restaurant(BaseModel):
    kind: Literal["restaurant"] = "restaurant"
    key: str
    id: str
    name: str
    cuisines: list[str] = []
    rating: str | None = None
    cost_for_two: str | None = None
    area: str | None = None
    distance_km: float | None = None
    delivery_minutes: int | None = None
    offer: str | None = None
    image_url: str | None = None
    open: bool = False


class Choice(BaseModel):
    id: str
    name: str
    price_paise: int | None = None
    in_stock: bool = True


class ChoiceGroup(BaseModel):
    id: str
    name: str
    choices: list[Choice]


class Dish(BaseModel):
    kind: Literal["dish"] = "dish"
    key: str
    id: str
    name: str
    restaurant_id: str
    restaurant_name: str | None = None
    price_paise: int | None = None
    veg: bool | None = None
    rating: str | None = None
    description: str | None = None
    image_url: str | None = None
    in_stock: bool = False
    customisable: bool = False
    details_loaded: bool = False
    variant_format: Literal["variants", "variantsV2"] | None = None
    price_model: Literal["additive", "combination"] | None = None
    groups: list[ChoiceGroup] = []
    blocked_reason: str | None = None


class Product(BaseModel):
    kind: Literal["product"] = "product"
    key: str
    spin_id: str
    sku_id: str
    name: str
    brand: str | None = None
    pack: str | None = None
    price_paise: int | None = None
    mrp_paise: int | None = None
    rating: str | None = None
    image_url: str | None = None
    in_stock: bool = False
    max_quantity: int | None = None


class Venue(BaseModel):
    kind: Literal["venue"] = "venue"
    key: str
    id: str
    name: str
    cuisines: list[str] = []
    rating: str | None = None
    cost_for_two: str | None = None
    area: str | None = None
    distance: str | None = None
    offer: str | None = None
    image_url: str | None = None
    latitude: float
    longitude: float


class Slot(BaseModel):
    kind: Literal["slot"] = "slot"
    key: str
    restaurant_id: str
    restaurant_name: str
    date: str | None = None
    time: str
    meal: str | None = None
    slot_id: int
    item_id: str
    reservation_time: int
    deal: str | None = None
    free: bool = False
    fee_text: str | None = None
    available: bool = False
    latitude: float
    longitude: float


Card = Annotated[Restaurant | Dish | Product | Venue | Slot, Field(discriminator="kind")]


class CartLine(BaseModel):
    id: str
    name: str
    detail: str | None = None
    quantity: int
    amount_paise: int | None = None
    in_stock: bool = True
    max_quantity: int | None = None


class Charge(BaseModel):
    label: str
    value: str


class Cart(BaseModel):
    service: Literal["food", "instamart"]
    lines: list[CartLine] = []
    merchant: str | None = None
    charges: list[Charge] = []
    total_paise: int | None = None
    address_id: str | None = None
    problems: list[str] = []


class CardsBlock(BaseModel):
    type: Literal["cards"] = "cards"
    service: Service
    title: str
    cards: list[Card]
    guests: int | None = None
    day: str | None = None


class CartBlock(BaseModel):
    type: Literal["cart"] = "cart"
    cart: Cart


class ConfirmBlock(BaseModel):
    type: Literal["confirm"] = "confirm"
    change_id: str
    service: Literal["food", "instamart", "address"]
    question: str
    removed: list[str]
    confirm_label: str




class SnapshotLine(BaseModel):
    name: str
    detail: str | None = None
    quantity: int
    amount_paise: int | None = None


class Snapshot(BaseModel):
    """Exactly what the owner approves. Any difference later cancels the approval."""

    service: Service
    merchant: str | None
    lines: list[SnapshotLine]
    charges: list[Charge]
    total_paise: int
    destination: str
    payment_method: str
    tool: str
    arguments: dict[str, Any]

    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class Review(BaseModel):
    approval_id: str
    snapshot_hash: str
    status: str
    service: Service
    merchant: str | None
    lines: list[SnapshotLine]
    charges: list[Charge]
    total_paise: int
    destination: str
    payment_method: str
    expires_at: float
    order_id: str | None = None
    detail: str | None = None
    can_place: bool = True


class ReviewBlock(BaseModel):
    type: Literal["review"] = "review"
    review: Review


Block = Annotated[CardsBlock | CartBlock | ConfirmBlock | ReviewBlock, Field(discriminator="type")]




class Address(BaseModel):
    id: str
    label: str
    line: str


class NewAddress(BaseModel):
    """What `create_address` needs. The names match Swiggy's arguments."""

    model_config = ConfigDict(str_strip_whitespace=True)

    fullAddress: str = Field(min_length=8, description="The complete address the user gave.")
    addressLine: str = Field(min_length=1, description="House or building number and street.")
    addressLine2: str = Field("", description="Flat, floor or wing. Empty if none was given.")
    locality: str | None = Field(None, description="Area or neighbourhood.")
    city: str = Field(min_length=2)
    postalCode: str = Field(pattern=r"^[1-9]\d{5}$", description="6-digit PIN code. Never guess.")
    addressCategory: Literal["HOME", "WORK", "OFFICE", "FRIENDS_AND_FAMILY", "OTHER"]
    addressTag: str | None = Field(None, description="A short label, such as Mom's place.")
    userName: str = Field(min_length=2, description="The account holder's name.")
    userPhone: str = Field(pattern=r"^[6-9]\d{9}$", description="10 digits, without +91.")
    receiverName: str | None = Field(None, description="Only when someone else receives orders.")
    receiverPhone: str | None = Field(None, pattern=r"^[6-9]\d{9}$")


class Answer(BaseModel):
    message: str
    blocks: list[Block] = []


# ================================================================================================
# Swiggy MCP servers and login
# ================================================================================================

SWIGGY_PATHS = {"food": "/food", "instamart": "/im", "dineout": "/dineout"}


def swiggy_url(settings: Settings, server: str) -> str:
    """The server's address from Cursor's mcp.json. The file is only read, never changed."""
    file = settings.cursor_mcp_file
    try:
        servers = json.loads(file.read_text(encoding="utf-8-sig"))["mcpServers"].values()
    except (OSError, ValueError, KeyError, AttributeError) as exc:
        raise SwiggyUnavailable(f"Cursor's server list could not be read: {file}") from exc
    for entry in servers:
        url = str(entry.get("url", ""))
        parts = urlsplit(url)
        # The login is sent to this address, so only Swiggy's own host is accepted.
        if (parts.scheme, parts.netloc, parts.path.rstrip("/")) == (
                "https", "mcp.swiggy.com", SWIGGY_PATHS[server]):
            return url
    raise SwiggyUnavailable(f"Add https://mcp.swiggy.com{SWIGGY_PATHS[server]} to {file}")


# Holds access tokens in plain text, so it lives in the user's home directory, outside the project.
TOKEN_DIR = Path.home() / ".swiggy_mcp"


async def _refuse_to_open(_url: str) -> None:
    raise RuntimeError("The app never opens a login by itself. Use the login command.")


def make_auth(*, interactive: bool) -> BrowserAuth:
    """Only the login command opens a browser."""
    return BrowserAuth(
        "MCP Python Client",
        store=FileOAuthStore(TOKEN_DIR, encryption_key=None),
        open_url=None if interactive else _refuse_to_open,
    )


# ================================================================================================
# Tool policy
# ================================================================================================

class ToolClass(StrEnum):
    READ = "read"
    CART = "cart"
    ADDRESS = "address"
    TRANSACTION = "transaction"
    BLOCKED = "blocked"


_READ = {
    "food": {
        "get_addresses", "search_restaurants", "search_menu", "get_restaurant_menu",
        "get_food_cart", "get_food_orders", "get_payment_options", "track_food_order",
    },
    "instamart": {
        "get_addresses", "search_products", "your_go_to_items", "get_cart", "get_orders",
        "get_payment_options",
    },
    "dineout": {
        "search_restaurants_dineout", "get_restaurant_details", "get_available_slots",
        "get_booking_status",
    },
}
_CART = {
    "food": {"update_food_cart", "flush_food_cart"},
    "instamart": {"update_cart", "clear_cart"},
    "dineout": set(),
}
_ADDRESS = {"food": {"create_address", "delete_address"}}
_TRANSACTION = {
    "food": {"place_food_order"},
    "instamart": {"checkout"},
    "dineout": {"book_table"},
}

# The only Swiggy tools a language model may call. Carts are changed by code (see carts.py).
AGENT_TOOLS = {
    "food": {"search_restaurants", "search_menu", "get_restaurant_menu"},
    "instamart": {"search_products", "your_go_to_items"},
    "dineout": {"search_restaurants_dineout", "get_available_slots"},
}


def classify(server: str, tool: str) -> ToolClass:
    if tool in _READ.get(server, ()):
        return ToolClass.READ
    if tool in _CART.get(server, ()):
        return ToolClass.CART
    if tool in _ADDRESS.get(server, ()):
        return ToolClass.ADDRESS
    if tool in _TRANSACTION.get(server, ()):
        return ToolClass.TRANSACTION
    return ToolClass.BLOCKED


# ================================================================================================
# Reading tool results
# ================================================================================================

def _failed(payload: Any) -> bool:
    return isinstance(payload, dict) and payload.get("success") is False


def _message(payload: Any) -> str | None:
    error = payload.get("error") if isinstance(payload, dict) else None
    text = error.get("message") if isinstance(error, dict) else error
    return text if isinstance(text, str) else None


def read_tool_data(result: Any) -> dict[str, Any]:
    structured = result.structured_content
    text = next((b.text for b in result.content or [] if b.type == "text"), None)
    try:
        envelope = json.loads(text) if text else None
    except json.JSONDecodeError:
        envelope = None  # A prose summary, which is never parsed as data.

    if result.is_error or _failed(structured) or _failed(envelope):
        message = _message(structured) or _message(envelope) or text
        raise ToolFailed(message or "Swiggy rejected the request without giving a reason.")
    if structured:
        return structured
    if isinstance(envelope, dict):
        siblings = {k: v for k, v in envelope.items() if k not in ("success", "message", "data")}
        data = envelope.get("data")
        if data is None:
            return siblings
        if isinstance(data, dict):
            return {**siblings, **data}
    raise SwiggyUnavailable("Swiggy's answer could not be read.")


# ================================================================================================
# Approval ledger
# ================================================================================================

APPROVAL_SECONDS = 300
_NEXT = {
    "PENDING": {"APPROVED", "REJECTED", "EXPIRED", "SUPERSEDED"},
    "APPROVED": {"EXECUTING", "EXPIRED", "SUPERSEDED", "FAILED"},
    "EXECUTING": {"SUCCEEDED", "FAILED", "UNKNOWN"},
    "UNKNOWN": {"SUCCEEDED", "FAILED"},
}


class Approval(BaseModel):
    approval_id: str
    run_id: str
    thread_id: str
    server: str
    tool: str
    arguments: dict[str, Any]
    snapshot: Snapshot
    snapshot_hash: str
    total_paise: int
    status: str
    expires_at: float
    order_id: str | None = None
    detail: str | None = None
    known_orders: list[str] | None = None


class Ledger:
    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        with self._db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS approvals (approval_id TEXT PRIMARY KEY, run_id TEXT,"
                " thread_id TEXT, server TEXT, status TEXT, expires_at REAL, sent_at REAL,"
                " call TEXT, snapshot TEXT, order_id TEXT, detail TEXT, known_orders TEXT)"
            )

    def _db(self) -> closing:
        db = sqlite3.connect(self._path, isolation_level=None, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)

    def create(self, run_id: str, thread_id: str, snapshot: Snapshot) -> Approval:
        approval_id = uuid.uuid4().hex
        call = json.dumps({"tool": snapshot.tool, "arguments": snapshot.arguments})
        with self._db() as db:
            db.execute(
                "INSERT INTO approvals (approval_id, run_id, thread_id, server, status, expires_at,"
                " call, snapshot) VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?)",
                (approval_id, run_id, thread_id, snapshot.service, time.time() + APPROVAL_SECONDS,
                 call, snapshot.model_dump_json()),
            )
        return self.get(approval_id)

    def get(self, approval_id: str) -> Approval:
        with self._db() as db:
            db.execute(
                "UPDATE approvals SET status='EXPIRED' WHERE approval_id=? AND expires_at<=?"
                " AND status IN ('PENDING','APPROVED')",
                (approval_id, time.time()),
            )
            row = db.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
        if row is None:
            raise Rejected("That review does not exist.")
        return self._parse(row)

    @staticmethod
    def _parse(row: sqlite3.Row) -> Approval:
        snapshot = Snapshot.model_validate_json(row["snapshot"])
        known = json.loads(row["known_orders"]) if row["known_orders"] else None
        return Approval(
            **{k: row[k] for k in ("approval_id", "run_id", "thread_id", "server", "status",
                                   "expires_at", "order_id", "detail")},
            **json.loads(row["call"]),
            snapshot=snapshot, snapshot_hash=snapshot.digest(),
            total_paise=snapshot.total_paise, known_orders=known,
        )

    def move(self, approval_id: str, old: str, new: str, *, order_id: str | None = None,
             detail: str | None = None) -> bool:
        """Change the status if it is still `old`. Return whether this caller won."""
        if new not in _NEXT.get(old, ()):
            raise ValueError(f"{old} to {new} is not allowed")
        fresh = " AND expires_at>?" if new in ("APPROVED", "EXECUTING") else ""
        values = [new, order_id, detail, approval_id, old] + ([time.time()] if fresh else [])
        with self._db() as db:
            done = db.execute(
                "UPDATE approvals SET status=?, order_id=COALESCE(?, order_id),"
                " detail=COALESCE(?, detail) WHERE approval_id=? AND status=?" + fresh, values
            )
            return done.rowcount == 1

    def mark_sent(self, approval_id: str) -> bool:
        """Record that the placement call is about to leave. True only once per approval."""
        with self._db() as db:
            done = db.execute(
                "UPDATE approvals SET sent_at=? WHERE approval_id=? AND status='EXECUTING'"
                " AND sent_at IS NULL", (time.time(), approval_id),
            )
            return done.rowcount == 1

    def save_known_orders(self, approval_id: str, order_ids: list[str]) -> None:
        with self._db() as db:
            db.execute("UPDATE approvals SET known_orders=? WHERE approval_id=?",
                       (json.dumps(order_ids), approval_id))

    def with_status(self, *statuses: str, server: str | None = None) -> list[Approval]:
        marks = ",".join("?" * len(statuses))
        query = f"SELECT * FROM approvals WHERE status IN ({marks})"
        with self._db() as db:
            rows = db.execute(query, statuses).fetchall()
        return [a for a in map(self._parse, rows) if server in (None, a.server)]

    def supersede_open(self, server: str) -> None:
        """A new review for a service replaces its earlier open reviews."""
        with self._db() as db:
            db.execute("UPDATE approvals SET status='SUPERSEDED' WHERE server=?"
                       " AND status='PENDING'", (server,))

    def expire_open(self) -> None:
        """After a restart, reviews in progress are gone, so none may be approved."""
        with self._db() as db:
            db.execute("UPDATE approvals SET status='EXPIRED'"
                       " WHERE status IN ('PENDING','APPROVED')")


# ================================================================================================
# Swiggy MCP client
# ================================================================================================

with warnings.catch_warnings():
    warnings.simplefilter("ignore", LangChainBetaWarning)
    from langchain.mcp import MCPAdapter


TIMEOUT_SECONDS = 25
READ_BUDGET_SECONDS = 30


class Gateway:
    def __init__(
        self,
        settings: Settings,
        ledger: Ledger,
        targets: Callable[[str], Any] | None = None,
    ) -> None:
        """The app always connects to Swiggy. Only the tests pass `targets`."""
        self._settings = settings
        self._ledger = ledger
        self._targets = targets
        self._auth = make_auth(interactive=False) if targets is None else None
        self._adapters: dict[str, MCPAdapter] = {}
        self._schemas: dict[str, dict[str, Any]] = {}
        self._connecting = asyncio.Lock()  # One lock, since Swiggy asks for one server at a time.

    async def tools(self, server: str) -> dict[str, Any]:
        """Return the discovered LangChain tools, by name, that policy allows at all."""
        await self._connect(server)
        return self._schemas[server]

    async def _connect(self, server: str) -> MCPAdapter:
        async with self._connecting:
            if adapter := self._adapters.get(server):
                return adapter
            adapter = MCPAdapter(Client(await self._target(server), timeout=TIMEOUT_SECONDS))
            try:
                await adapter.__aenter__()
                discovered = await adapter.list_tools()
            except Exception as exc:
                log.warning("connect server=%s failed=%s", server, type(exc).__name__)
                raise SwiggyUnavailable(
                    f"Swiggy refused or dropped the connection to {server.title()}. "
                    "Nothing was changed."
                ) from exc
            allowed = {}
            for tool in discovered:
                if classify(server, tool.name) is ToolClass.BLOCKED:
                    log.info("blocked unlisted tool server=%s tool=%s", server, tool.name)
                else:
                    allowed[tool.name] = tool
            self._adapters[server], self._schemas[server] = adapter, allowed
            return adapter

    async def _target(self, server: str) -> Any:
        if self._targets:
            return self._targets(server)
        url = swiggy_url(self._settings, server)
        auth = self._auth.for_server(url)
        if await auth.get_tokens() is None:
            raise LoginRequired(
                f"Log in to Swiggy {server.title()} first. In a terminal, run: "
                f".venv\\Scripts\\python langgraph_orchestrator.py login {server}"
            )
        return StreamableHttpTransport(url, auth=auth)

    async def read(self, server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Call a read-only tool. Retries when Swiggy is unavailable."""
        self._require(server, tool, ToolClass.READ)
        deadline = time.monotonic() + READ_BUDGET_SECONDS
        delay = 0.5
        while True:
            try:
                return await self._call(server, tool, args)
            except SwiggyUnavailable:
                wait = delay * random.uniform(0.75, 1.25)
                if time.monotonic() + wait > deadline or delay > 2:
                    raise
                await asyncio.sleep(wait)
                delay *= 2

    async def change_cart(self, server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Call a cart tool once. The caller re-reads the cart to see what happened."""
        self._require(server, tool, ToolClass.CART)
        return await self._call(server, tool, args)

    async def change_address(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Create or delete a saved address, once. Only `Addresses.confirm` calls this."""
        self._require("food", tool, ToolClass.ADDRESS)
        return await self._call("food", tool, args)

    async def transact(self, approval_id: str) -> dict[str, Any]:
        """Send the one placement call that this approval allows. Never retried.

        The call comes from the ledger, not from the caller, so nothing else can be sent.
        """
        record = self._ledger.get(approval_id)
        self._require(record.server, record.tool, ToolClass.TRANSACTION)
        if not self._settings.transactions_enabled:
            raise ToolBlocked("Real orders are switched off (TRANSACTIONS_ENABLED=false).")
        if record.total_paise > self._settings.max_order_paise:
            raise ToolBlocked("The total is above the spending limit.")
        await self.tools(record.server)  # Connect before the point of no return.
        if not self._ledger.mark_sent(approval_id):
            raise ToolBlocked("This approval was already used.")
        return await self._call(record.server, record.tool, record.arguments)

    def _require(self, server: str, tool: str, expected: ToolClass) -> None:
        if classify(server, tool) is not expected:
            log.warning("policy refused server=%s tool=%s", server, tool)
            raise ToolBlocked(f"The tool {tool} is not allowed here.")

    async def _call(self, server: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        call_id, started, status = uuid.uuid4().hex[:8], time.monotonic(), "error"
        try:
            adapter = await self._connect(server)
            if tool not in self._schemas[server]:
                raise ToolBlocked(f"Swiggy does not offer {tool} on this account right now.")
            result = await adapter.client.call_tool(tool, args, raise_on_error=False)
            data = read_tool_data(result)
            status = "ok"
            return data
        except AppError as exc:
            status = type(exc).__name__
            raise
        except Exception as exc:
            status = type(exc).__name__
            await self._drop(server)
            raise SwiggyUnavailable("Swiggy did not answer properly.") from exc
        finally:
            log.info(
                "call id=%s server=%s tool=%s args=%s ms=%d status=%s",
                call_id, server, tool, sorted(args), (time.monotonic() - started) * 1000, status,
            )

    async def _drop(self, server: str) -> None:
        """Forget a broken connection, so that the next call opens a new one."""
        adapter = self._adapters.pop(server, None)
        if adapter:
            try:
                await adapter.__aexit__(None, None, None)
            except Exception as exc:
                log.info("closing server=%s raised %s", server, type(exc).__name__)

    async def close(self) -> None:
        for server in list(self._adapters):
            await self._drop(server)
