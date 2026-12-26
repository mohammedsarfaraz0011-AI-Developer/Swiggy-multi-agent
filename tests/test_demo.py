import httpx
import pytest
from conftest import ORIGIN
from demo import API_PORT, WEB_PORT, demo_services

import swiggy_sub_agents
from langgraph_orchestrator import Services, create_app


async def _session(services: Services) -> dict:
    transport = httpx.ASGITransport(app=create_app(services))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
        got = await c.get("/session", headers={"origin": services.settings.web_origin})
    assert got.status_code == 200
    return got.json()


async def test_demo_is_labelled_and_cut_off_from_the_live_app(settings, tmp_path):
    folder = tmp_path / "demo"
    folder.mkdir()
    services = demo_services(settings, folder)
    assert (await _session(services))["test_data"] is True
    assert services.gateway._auth is None  # No Swiggy login is even loaded.
    assert services.settings.ledger_path.parent == folder != settings.ledger_path.parent
    assert services.settings.web_origin != ORIGIN
    assert {WEB_PORT, API_PORT}.isdisjoint({3000, 8000})


@pytest.mark.parametrize("ordering", [True, False])
async def test_live_is_never_labelled_test_data(settings, tmp_path, monkeypatch, ordering):
    monkeypatch.setattr(swiggy_sub_agents, "TOKEN_DIR", tmp_path / "login")
    live = Services(settings.model_copy(update={"transactions_enabled": ordering}))
    assert (await _session(live))["test_data"] is False
