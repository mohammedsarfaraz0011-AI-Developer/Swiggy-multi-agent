from contextlib import asynccontextmanager

import httpx
import pytest
from fake_swiggy import FakeSwiggy, KeywordAssistant

from langgraph_orchestrator import Services, create_app
from swiggy_sub_agents import Settings

ORIGIN = "http://127.0.0.1:3000"
T = "/threads/t1"


class Api:
    """The app through HTTP, as the browser uses it."""

    def __init__(self, client: httpx.AsyncClient, services: Services, fake: FakeSwiggy) -> None:
        self.http, self.services, self.fake = client, services, fake
        self.headers = {"origin": ORIGIN, "x-session-token": services.token}

    async def post(self, path: str, body: dict | None = None, ok: bool = True):
        r = await self.http.post(path, json=body or {}, headers=self.headers)
        assert not ok or r.status_code == 200, r.text
        return r.json() if ok else r

    async def get(self, path: str):
        return (await self.http.get(path, headers=self.headers)).json()

    async def say(self, text: str) -> list[dict]:
        import json

        r = await self.http.post(f"{T}/messages", json={"text": text}, headers=self.headers)
        return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]

    async def grocery_review(self) -> dict:
        await self.say("milk")
        await self.post(f"{T}/carts/add", {"key": "product:s2", "quantity": 2})
        return await self.post(f"{T}/reviews", {"service": "instamart"})

    async def food_review(self) -> dict:
        await self.say("biryani")
        await self.post(f"{T}/menu", {"key": "restaurant:r1"})
        await self.post(f"{T}/carts/add", {"key": "dish:r1:d2"})
        return await self.post(f"{T}/reviews", {"service": "food"})

    async def table_review(self) -> dict:
        await self.say("book a table for 2")
        got = await self.post(f"{T}/slots", {"key": "venue:v1", "date": "2027-01-09"})
        key = got["blocks"][0]["cards"][0]["key"]
        return await self.post(f"{T}/reviews",
                               {"service": "dineout", "slot_key": key, "guests": 2})

    async def approve(self, review: dict, ok: bool = True):
        return await self.post(f"/approvals/{review['approval_id']}/approve",
                               {"snapshot_hash": review["snapshot_hash"]}, ok)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(_env_file=None, openai_api_key="unused-in-tests", transactions_enabled=True,
                    langsmith_api_key="",  # Tests never send traces, whatever .env says.
                    ledger_path=tmp_path / "ledger.sqlite3")


@pytest.fixture
def make_api(settings):
    @asynccontextmanager
    async def make(fake: FakeSwiggy | None = None, assistant=None):
        fake = fake or FakeSwiggy()
        services = Services(settings, fake.servers.__getitem__, assistant or KeywordAssistant(),
                            reconcile_wait=0)
        app = create_app(services)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as c:
            api = Api(c, services, fake)
            await services.checkout.recover()
            await api.post(f"{T}/address", {"address_id": "addr_home"})
            yield api
            await services.gateway.close()

    return make
