import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import T
from langchain_core.messages import HumanMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from test_safety import FakeModel, _result, _route

import langgraph_orchestrator
import swiggy_sub_agents
from langgraph_orchestrator import OpenAIAssistant
from swiggy_sub_agents import (
    SwiggyUnavailable,
    Toolbox,
    ToolFailed,
    read_tool_data,
    rupees,
    swiggy_url,
    to_paise,
)


@pytest.mark.parametrize(("value", "paise"), [
    ("₹1,145.50", 114550), ("₹145", 14500), (80, 8000), (35.7, 3570), ("Rs. 20", 2000),
    ("FREE", None), (None, None), (True, None), ("₹-5", None), ("₹10 + ₹5", None)])
def test_money(value, paise):
    assert to_paise(value) == paise


def test_rupees():
    assert (rupees(14500), rupees(114550)) == ("₹145", "₹1,145.50")


def _mcp(structured=None, text=None, error=False):
    content = [SimpleNamespace(type="text", text=text)] if text else []
    return SimpleNamespace(structured_content=structured, content=content, is_error=error)


def test_results_follow_swiggy_rules():
    assert read_tool_data(_mcp({"a": 1}, "prose")) == {"a": 1}
    text = '{"success": true, "data": {"x": 1}, "latitude": 2}'
    assert read_tool_data(_mcp(None, text)) == {"x": 1, "latitude": 2}
    for bad in (_mcp({"success": False, "error": {"message": "no"}}), _mcp(None, "no", True),
                _mcp(None, '{"success": false, "error": "no"}')):
        with pytest.raises(ToolFailed, match="no"):
            read_tool_data(bad)


async def test_adding_groceries_keeps_the_rest_of_the_cart(make_api):
    async with make_api() as api:
        await api.say("milk and eggs")
        await api.post(f"{T}/carts/add", {"key": "product:s2"})
        got = await api.post(f"{T}/carts/add", {"key": "product:s3"})
        assert {x["id"]: x["quantity"] for x in got["blocks"][0]["cart"]["lines"]} == {
            "s2": 1, "s3": 1}


async def test_dish_options_survive_later_changes(make_api):
    async with make_api() as api:
        await api.say("biryani")
        await api.post(f"{T}/menu", {"key": "restaurant:r1"})
        r = await api.post(f"{T}/carts/add", {"key": "dish:r1:d1"}, ok=False)
        assert r.status_code == 409 and "options" in r.text
        await api.post(f"{T}/carts/add", {"key": "dish:r1:d1", "selections": {"size": "full"}})
        got = await api.post(f"{T}/carts/add", {"key": "dish:r1:d2"})
        lines = got["blocks"][0]["cart"]["lines"]
        assert [(x["name"], x["detail"]) for x in lines] == [
            ("Chicken Dum Biryani", "Full"), ("Veg Dum Biryani", None)]


async def test_other_restaurant_asks_before_replacing(make_api):
    async with make_api() as api:
        await api.food_review()
        await api.post(f"{T}/menu", {"key": "restaurant:r2"})
        ask = (await api.post(f"{T}/carts/add", {"key": "dish:r2:d5"}))["blocks"][0]
        assert ask["type"] == "confirm" and ask["removed"] == ["1 × Veg Dum Biryani"]
        assert (await api.get(f"{T}/carts/food"))["merchant"] == "Sample Biryani House"
        await api.post(f"{T}/changes/{ask['change_id']}/confirm")
        assert (await api.get(f"{T}/carts/food"))["merchant"] == "Example Dosa Corner"
        r = await api.post(f"{T}/changes/{ask['change_id']}/confirm", ok=False)
        assert r.status_code == 409


async def test_other_address_asks_before_clearing_groceries(make_api):
    async with make_api() as api:
        await api.grocery_review()
        await api.post(f"{T}/address", {"address_id": "addr_work"})
        r = await api.post(f"{T}/reviews", {"service": "instamart"}, ok=False)
        assert r.status_code == 409 and "different address" in r.text
        ask = (await api.post(f"{T}/carts/add", {"key": "product:s2"}))["blocks"][0]
        assert ask["type"] == "confirm"


async def test_buttons_remove_at_once_but_the_agent_must_ask(make_api):
    model = FakeModel(offered=[], seen=[], calls=[
        _route("instamart"), ("search_products", {"query": "milk"}),
        ("add_to_cart", {"key": "product:s2", "quantity": 2}), _result(),
        _route("instamart"), ("set_cart_quantity", {"line_id": "s2", "quantity": 0}), _result()])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        await api.say("add 2 litres of milk")
        assert api.fake.grocery[0].quantity == 2
        events = await api.say("remove the milk")
        block = next(e for e in events if e["type"] == "answer")["blocks"][0]
        assert block["type"] == "confirm" and api.fake.grocery[0].quantity == 2
        await api.post(f"{T}/carts/instamart/quantity", {"line_id": "s2", "quantity": 0})
        assert api.fake.grocery == []


async def test_model_sees_no_address_and_cannot_choose_one(make_api):
    model = FakeModel(offered=[], seen=[], calls=[
        _route("food"), ("search_menu", {"query": "biryani", "addressId": "addr_work"}),
        _result(selected_keys=["dish:r1:d2", "dish:fake"])])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        events = await api.say("veg biryani")
        cards = next(e for e in events if e["type"] == "answer")["blocks"][0]["cards"]
        assert [c["price_paise"] for c in cards] == [19900]
        assert "Residency" not in str(model.seen) and "addr_home" not in str(model.seen)


async def test_paid_table_is_refused_and_party_size_is_required(make_api):
    async with make_api() as api:
        await api.table_review()
        got = await api.post(f"{T}/slots", {"key": "venue:v1", "date": "2027-01-09"})
        paid = next(c for c in got["blocks"][0]["cards"] if not c["free"])
        body = {"service": "dineout", "slot_key": paid["key"], "guests": 2}
        assert "online payment" in (await api.post(f"{T}/reviews", body, ok=False)).text
        r = await api.post(f"{T}/reviews", body | {"guests": None}, ok=False)
        assert r.status_code == 409


async def test_health(make_api):
    async with make_api() as api:
        assert all("connected" in v for v in (await api.get("/health")).values())


@pytest.mark.parametrize("domain", ["food", "instamart", "dineout", "address"])
async def test_openai_accepts_every_agent_tool(make_api, domain):
    """OpenAI rejected all agent turns: a stray `kwargs` argument, under forced strict schemas."""
    strict = []

    class Recorder(FakeModel):
        def bind_tools(self, tools, **kwargs):
            strict.append(kwargs.get("strict"))
            return super().bind_tools(tools, **kwargs)

    async with make_api() as api:
        talk = api.services.graph.talk("t")
        box = Toolbox(domain, talk, api.services.gateway, api.services.carts,
                      api.services.addresses)
        for tool in await box.langchain_tools():
            schema = convert_to_openai_tool(tool)["function"]["parameters"]
            assert "kwargs" not in schema["properties"], tool.name
            assert set(schema.get("required", [])) <= set(schema["properties"]), tool.name
        model = Recorder(calls=[_result()], offered=[], seen=[])
        await OpenAIAssistant(model).act([HumanMessage("hi")], "hi", box)
        assert strict and not any(strict)


async def test_one_task_keeps_the_users_own_words(make_api):
    """The router reworded "I need milk" as "Order milk", and the agent added it unasked."""
    model = FakeModel(calls=[_route("instamart"), _result()], offered=[], seen=[])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        await api.say("I need 1 litre of milk")
    assert model.seen[-1][-1].text == "I need 1 litre of milk"


@pytest.mark.parametrize(("offset", "kept"), [(1, True), (-1, False), (None, False)])
async def test_the_requested_table_date_reaches_the_cards(make_api, offset, kept):
    """The date was dropped, so a table asked for tomorrow was offered for today."""
    day = (date.today() + timedelta(offset)).isoformat() if offset else "tomorrow"
    model = FakeModel(offered=[], seen=[], calls=[
        _route("dineout"),
        ("search_restaurants_dineout", {"query": "Italian", "latitude": 17.4, "longitude": 78.4}),
        _result(selected_keys=["venue:v1"], guests=4, day=day)])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        events = await api.say("Italian table tomorrow for 4")
    block = next(e for e in events if e["type"] == "answer")["blocks"][0]
    assert (block["guests"], block["day"]) == (4, day if kept else None)


async def test_table_times_appear_even_if_the_model_selects_none(make_api):
    model = FakeModel(offered=[], seen=[], calls=[
        _route("dineout"),
        ("search_restaurants_dineout", {"query": "Italian", "latitude": 17.4, "longitude": 78.4}),
        ("get_available_slots", {"restaurantId": "v1", "date": "2027-01-09"}),
        _result(guests=4)])
    async with make_api(assistant=OpenAIAssistant(model)) as api:
        events = await api.say("Italian table for 4 on 9 January")
    block = next(e for e in events if e["type"] == "answer")["blocks"][0]
    assert {(c["kind"], c["date"]) for c in block["cards"]} == {("slot", "2027-01-09")}


NEW = {"fullAddress": "7 Sample Street, Madhapur", "addressLine": "7 Sample Street",
       "city": "Hyderabad", "postalCode": "500081", "addressCategory": "HOME",
       "userName": "Test Person", "userPhone": "9000000000"}


def _address_turn(tool, args):
    return OpenAIAssistant(FakeModel(offered=[], seen=[], calls=[
        _route("address"), (tool, args), _result()]))


@pytest.mark.parametrize(("tool", "args", "calls"), [
    ("create_address", NEW, ["create"]),
    ("update_address", NEW | {"key": "address:2"}, ["create", "delete"]),
    ("delete_address", {"key": "address:2"}, ["delete"])])
async def test_address_changes_wait_for_the_button(make_api, tool, args, calls):
    async with make_api(assistant=_address_turn(tool, args)) as api:
        events = await api.say("please do it")
        ask = next(e for e in events if e["type"] == "answer")["blocks"][0]
        assert ask["type"] == "confirm" and api.fake.address_calls == []
        got = await api.post(f"{T}/changes/{ask['change_id']}/confirm")
        assert api.fake.address_calls == calls and got["message"]
        ids = [a["id"] for a in await api.get("/addresses")]
        assert ("addr_work" in ids) == (tool == "create_address")
        r = await api.post(f"{T}/changes/{ask['change_id']}/confirm", ok=False)
        assert r.status_code == 409 and api.fake.address_calls == calls


async def test_incomplete_address_is_sent_back_to_the_agent(make_api):
    assistant = _address_turn("create_address", NEW | {"postalCode": "12"})
    async with make_api(assistant=assistant) as api:
        events = await api.say("add my address")
        assert next(e for e in events if e["type"] == "answer")["blocks"] == []
        assert "postalCode" in str(assistant._model.seen[-1][-1].content)


async def test_deleting_the_chosen_address_unselects_it(make_api):
    async with make_api(assistant=_address_turn("delete_address", {"key": "address:1"})) as api:
        events = await api.say("delete home")
        ask = next(e for e in events if e["type"] == "answer")["blocks"][0]
        await api.post(f"{T}/changes/{ask['change_id']}/confirm")
        assert api.services.graph.talk("t1").address_id is None


def test_servers_come_from_cursors_file(settings, tmp_path):
    file = tmp_path / "mcp.json"
    settings.cursor_mcp_file = file
    good = {"swiggy-food": {"type": "http", "url": "https://mcp.swiggy.com/food"}}
    file.write_text(json.dumps({"mcpServers": good}))
    assert swiggy_url(settings, "food") == "https://mcp.swiggy.com/food"
    with pytest.raises(SwiggyUnavailable):
        swiggy_url(settings, "dineout")
    for url in ("http://mcp.swiggy.com/food", "https://mcp.swiggy.com.evil.example/food",
                "https://x@mcp.swiggy.com/food"):
        file.write_text(json.dumps({"mcpServers": {"swiggy-food": {"url": url}}}))
        with pytest.raises(SwiggyUnavailable):
            swiggy_url(settings, "food")


def test_the_app_never_uses_test_data():
    for module in (langgraph_orchestrator, swiggy_sub_agents):
        code = Path(module.__file__).read_text(encoding="utf8").lower()
        assert "fake_swiggy" not in code and "mock" not in code
