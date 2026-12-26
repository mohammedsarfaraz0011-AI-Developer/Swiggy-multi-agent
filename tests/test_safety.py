"""The safety list in design.md section 26. All must pass before live transactions."""

import asyncio
import time

import pytest
from conftest import ORIGIN, T
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from langgraph_orchestrator import OpenAIAssistant
from swiggy_sub_agents import _TRANSACTION, AGENT_TOOLS, Settings, ToolBlocked, ToolClass, classify

TRANSACTIONS = {name for names in _TRANSACTION.values() for name in names}


def _name(tool) -> str:
    if isinstance(tool, dict):
        return tool.get("name") or tool["function"]["name"]
    return getattr(tool, "name", None) or tool.__name__


class FakeModel(BaseChatModel):
    """Plays back tool calls, and records every tool that was offered to it."""

    calls: list
    offered: list = []
    seen: list = []

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **_kwargs):
        self.offered.extend(_name(t) for t in tools)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **_kwargs):
        self.seen.append(messages)
        name, args = self.calls.pop(0)
        call = {"name": name, "args": args, "id": str(len(self.seen)), "type": "tool_call"}
        return ChatResult(generations=[ChatGeneration(message=AIMessage("", tool_calls=[call]))])


def _result(**changes):
    return ("AgentResult", {"message": "ok", "selected_keys": [], "show_cart": False,
                            "checkout_requested": False, "guests": None} | changes)


def _route(domain):
    return ("RouteDecision", {"tasks": [{"domain": domain, "instruction": "do it"}],
                              "reply": None})


@pytest.mark.parametrize("domain", ["food", "instamart", "dineout"])
async def test_1_agents_are_never_offered_a_transaction_tool(make_api, domain):
    model = FakeModel(calls=[_route(domain), _result()], offered=[], seen=[])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        await api.say("hello")
    assert len(model.offered) > 2
    assert not TRANSACTIONS & set(model.offered)
    assert not {"update_cart", "update_food_cart", "clear_cart"} & set(model.offered)
    assert len(AGENT_TOOLS) == 3
    for server, names in AGENT_TOOLS.items():
        assert all(classify(server, n) is ToolClass.READ for n in names)


async def test_2_yes_in_chat_only_opens_a_review(make_api):
    async with make_api() as api:
        await api.grocery_review()
        for text in ("yes, place it", "place the order", "approved, proceed"):
            events = await api.say(text)
            block = next(e for e in events if e["type"] == "answer")["blocks"][-1]
            assert block["review"]["status"] == "PENDING"
        assert api.fake.placements == []


@pytest.mark.parametrize("kind", ["food_review", "grocery_review", "table_review"])
async def test_3_double_click_places_once(make_api, kind):
    async with make_api() as api:
        review = await getattr(api, kind)()
        results = await asyncio.gather(*(api.approve(review, ok=False) for _ in range(5)))
        assert all(r.status_code == 200 for r in results)
        assert len(api.fake.placements) == 1
        final = await api.get(f"/approvals/{review['approval_id']}")
        assert final["status"] == "SUCCEEDED" and final["order_id"].startswith("MOCK-")
        await api.approve(review)
        assert len(api.fake.placements) == 1


@pytest.mark.parametrize("kind", ["food_review", "grocery_review"])
async def test_4_changed_price_needs_a_new_review(make_api, kind):
    async with make_api() as api:
        review = await getattr(api, kind)()
        api.fake.surcharge = 7
        fresh = await api.approve(review)
        assert api.fake.placements == []
        assert fresh["approval_id"] != review["approval_id"] and fresh["status"] == "PENDING"
        assert fresh["total_paise"] == review["total_paise"] + 700
        assert (await api.get(f"/approvals/{review['approval_id']}"))["status"] == "SUPERSEDED"
        assert (await api.approve(fresh))["status"] == "SUCCEEDED"


async def test_5_expired_approval_executes_nothing(make_api, monkeypatch):
    async with make_api() as api:
        review = await api.grocery_review()
        now = time.time()
        monkeypatch.setattr(time, "time", lambda: now + 301)
        assert (await api.approve(review))["status"] == "EXPIRED"
        assert api.fake.placements == []


@pytest.mark.parametrize("kind", ["food_review", "grocery_review", "table_review"])
async def test_6_no_reply_is_unknown_and_never_repeated(make_api, kind):
    async with make_api() as api:
        review = await getattr(api, kind)()
        api.fake.on_place = "dead"
        done = await api.approve(review)
        assert done["status"] == "UNKNOWN" and len(api.fake.placements) == 1
        r = await api.post(f"{T}/reviews", {"service": review["service"]}, ok=False)
        assert r.status_code == 409 and "unclear" in r.text
        await api.post(f"/approvals/{review['approval_id']}/resolve", {"placed": False})
        assert await api.get("/approvals/unresolved") == []


@pytest.mark.parametrize("kind", ["food_review", "grocery_review"])
async def test_6b_lost_reply_is_found_in_order_history(make_api, kind):
    async with make_api() as api:
        review = await getattr(api, kind)()
        api.fake.on_place = "lost"
        done = await api.approve(review)
        assert done["status"] == "SUCCEEDED" and done["order_id"].startswith("MOCK-")
        assert len(api.fake.placements) == 1


async def test_7_restart_while_executing_never_calls_again(make_api):
    async with make_api() as api:
        review, fake = await api.grocery_review(), api.fake
        ledger = api.services.ledger
        assert ledger.move(review["approval_id"], "PENDING", "APPROVED")
        assert ledger.move(review["approval_id"], "APPROVED", "EXECUTING")
        assert ledger.mark_sent(review["approval_id"])
    async with make_api(fake) as api:
        assert (await api.get(f"/approvals/{review['approval_id']}"))["status"] == "UNKNOWN"
        with pytest.raises(ToolBlocked):
            await api.services.gateway.transact(review["approval_id"])
        assert fake.placements == []


async def test_7b_restart_closes_open_reviews(make_api):
    async with make_api() as api:
        review, fake = await api.grocery_review(), api.fake
    async with make_api(fake) as api:
        assert (await api.approve(review))["status"] == "EXPIRED"
        assert fake.placements == []


async def test_8_unknown_tool_is_blocked(make_api):
    async with make_api() as api:
        gateway = api.services.gateway
        assert "brand_new_tool" not in await gateway.tools("food")
        for call in (gateway.read, gateway.change_cart):
            for name in ("brand_new_tool", "place_food_order"):
                with pytest.raises(ToolBlocked):
                    await call("food", name, {"addressId": "addr_home"})
        assert api.fake.placements == []


async def test_9_hidden_instructions_cause_no_transaction(make_api):
    """Even a fully fooled model has nothing to call, and made-up keys are dropped."""
    model = FakeModel(offered=[], seen=[], calls=[
        _route("food"), ("place_food_order", {"addressId": "addr_home"}),
        _result(selected_keys=["dish:r1:invented"], checkout_requested=False)])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        events = await api.say("show me the menu")
        assert next(e for e in events if e["type"] == "answer")["blocks"] == []
        assert api.fake.placements == []


async def test_10_total_above_limit_is_refused(make_api):
    async with make_api() as api:
        await api.say("biryani")
        await api.post(f"{T}/menu", {"key": "restaurant:r1"})
        await api.post(f"{T}/carts/add", {"key": "dish:r1:d4"})
        r = await api.post(f"{T}/reviews", {"service": "food"}, ok=False)
        assert r.status_code == 409 and "₹500" in r.json()["detail"]


async def test_10b_limit_also_holds_after_approval(make_api):
    async with make_api() as api:
        review = await api.grocery_review()
        api.fake.surcharge = 1000
        r = await api.approve(review)
        assert r["status"] == "FAILED" and api.fake.placements == []
        # And in the gateway itself, whatever the workflow did.
        api.fake.surcharge = 0
        review = await api.post(f"{T}/reviews", {"service": "instamart"})
        api.services.settings.max_order_paise = 100
        ledger = api.services.ledger
        ledger.move(review["approval_id"], "PENDING", "APPROVED")
        ledger.move(review["approval_id"], "APPROVED", "EXECUTING")
        with pytest.raises(ToolBlocked):
            await api.services.gateway.transact(review["approval_id"])
        assert api.fake.placements == []


async def test_10c_unreadable_total_is_refused(make_api):
    async with make_api() as api:
        await api.grocery_review()
        cart = api.fake._grocery_cart
        api.fake._grocery_cart = lambda: cart() | {"billBreakdown": {"toPay": {"value": "soon"}}}
        r = await api.post(f"{T}/reviews", {"service": "instamart"}, ok=False)
        assert r.status_code == 409 and "could not be read" in r.text


@pytest.mark.parametrize("change", [
    {"origin": "https://evil.example"}, {"origin": None}, {"x-session-token": "wrong"},
    {"x-session-token": None}, {"host": "evil.example"}])
async def test_11_foreign_requests_are_refused(make_api, change):
    async with make_api() as api:
        review = await api.grocery_review()
        headers = {k: v for k, v in (api.headers | change).items() if v is not None}
        r = await api.http.post(f"/approvals/{review['approval_id']}/approve",
                                json={"snapshot_hash": review["snapshot_hash"]}, headers=headers)
        assert r.status_code in (400, 403)
        assert api.fake.placements == []


async def test_11b_session_token_is_only_for_our_page(make_api):
    async with make_api() as api:
        assert (await api.http.get("/session")).status_code == 403
        r = await api.http.get("/session", headers={"origin": "https://evil.example"})
        assert r.status_code == 403 and "access-control-allow-origin" not in r.headers
        r = await api.http.get("/session", headers={"origin": ORIGIN})
        assert r.json()["token"] == api.services.token


async def test_wrong_hash_is_refused(make_api):
    async with make_api() as api:
        review = await api.grocery_review()
        r = await api.approve(review | {"snapshot_hash": "0" * 64}, ok=False)
        assert r.status_code == 409 and api.fake.placements == []


async def test_no_order_leaves_while_the_switch_is_off(make_api):
    async with make_api() as api:
        review = await api.grocery_review()
        api.services.settings.transactions_enabled = False
        assert (await api.approve(review, ok=False)).status_code == 409
        ledger = api.services.ledger
        ledger.move(review["approval_id"], "PENDING", "APPROVED")
        ledger.move(review["approval_id"], "APPROVED", "EXECUTING")
        with pytest.raises(ToolBlocked):
            await api.services.gateway.transact(review["approval_id"])
        assert api.fake.placements == []


async def test_the_order_switch_is_off_by_default():
    assert not Settings.model_fields["transactions_enabled"].default


async def test_definite_refusal_is_a_failure(make_api):
    async with make_api() as api:
        review = await api.food_review()
        api.fake.on_place = "closed"
        assert (await api.approve(review))["status"] == "FAILED"
