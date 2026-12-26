import httpx
import pytest
from conftest import ORIGIN
from demo import API_PORT, WEB_PORT, demo_services, hosted_services
from pydantic import SecretStr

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


async def test_hosted_demo_accepts_only_its_web_app(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "api.example.com")
    services = hosted_services(settings.model_copy(update={
        "web_origin": "https://web.example.com/", "langsmith_api_key": SecretStr("key")}), tmp_path)
    assert services.gateway._auth is None and services.tracing is None
    transport = httpx.ASGITransport(app=create_app(services))
    web = {"origin": "https://web.example.com"}
    async with httpx.AsyncClient(transport=transport, base_url="https://api.example.com") as c:
        opened = await c.get("/session", headers=web)
        assert opened.json()["test_data"] is True
        assert opened.headers["access-control-allow-origin"] == web["origin"]
        evil = {"origin": "https://evil.example"}
        assert (await c.get("/session", headers=evil)).status_code == 403
        assert (await c.get("https://other.example.com/session", headers=web)).status_code == 400
