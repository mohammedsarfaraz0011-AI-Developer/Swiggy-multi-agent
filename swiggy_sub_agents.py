"""The four Swiggy sub agents: food, instamart, dineout and address.

This file holds the MCP client, the tool policy, the tools, the system prompts and the agents.
`langgraph_orchestrator.py` decides which agent answers, and owns checkout, the web API and the
terminal. No sub agent can place an order.
"""

import logging
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import SecretStr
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
