"""What tracing sends. A local server stands in for LangSmith, so nothing leaves the computer."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import langsmith
import pytest
from fake_swiggy import FakeSwiggy
from pydantic import Field, SecretStr
from test_safety import FakeModel, _result, _route

from langgraph_orchestrator import OpenAIAssistant, Services

PRIVATE = "Plot 77 Neelam Street"


class Model(FakeModel):
    calls: list = Field(repr=False)  # A trace includes the model's repr. This is not chat text.

    def with_structured_output(self, schema, **_kwargs):
        from langchain_core.runnables import RunnableLambda
        return self | RunnableLambda(lambda m: schema(**m.tool_calls[0]["args"]))


@pytest.fixture
def langsmith_server(monkeypatch):
    for name in ("LANGSMITH_TRACING", "LANGSMITH_PROJECT"):
        monkeypatch.delenv(name, raising=False)
    received: list[tuple[str, bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            # No compression, so that the test can read the traces.
            self._reply({"version": "0.13.0", "batch_ingest_config": {
                "use_multipart_endpoint": True, "scale_up_qsize_trigger": 1000,
                "scale_up_nthreads_limit": 1, "scale_down_nempty_trigger": 4,
                "size_limit": 100, "size_limit_bytes": 20_000_000}, "instance_flags": {}})

        def do_POST(self):  # noqa: N802
            if self.headers.get("transfer-encoding") == "chunked":
                body = b""
                while size := int(self.rfile.readline(), 16):
                    body += self.rfile.read(size)
                    self.rfile.readline()
            else:
                body = self.rfile.read(int(self.headers["content-length"]))
            received.append((self.path, body))
            self._reply({})

        def _reply(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()


async def _chat(settings, url: str, received: list, *, test_data: bool, calls: list,
                **changes) -> str:
    settings = settings.model_copy(update={
        "langsmith_api_key": SecretStr("test-key"), "langsmith_endpoint": url} | changes)
    services = Services(settings, FakeSwiggy().servers.__getitem__,
                        OpenAIAssistant(Model(calls=calls)), reconcile_wait=0)
    if services.tracing and not test_data:
        # The tests cannot use the live server, so make the tracing think that it is live.
        await services.tracing.close()
        services.tracing.__init__(settings, test_data=False)
    services.graph.talk("t1").address_id = "addr_home"
    async for _ in services.graph.stream("t1", f"biryani to {PRIVATE}"):
        pass
    await services.close()
    return b"\n".join(body for _, body in received).decode("utf8", "replace")


def _calls():
    return [_route("food"), ("search_menu", {"query": f"biryani {PRIVATE}"}),
            _result(message=f"Sending to {PRIVATE}")]


async def test_a_live_trace_has_structure_but_no_text(settings, langsmith_server):
    sent = await _chat(settings, *langsmith_server, test_data=False, calls=_calls())
    for name in ("food_stori", "orchestrator", "food_agent", "search_menu", "swiggy-agent"):
        assert name in sent
    for private in (PRIVATE, "Neelam", "biryani", "Biryani", "Banjara", "unused-in-tests"):
        assert private not in sent


async def test_a_live_error_is_sent_as_its_type_only(settings, langsmith_server):
    bad = ("RouteDecision", {"tasks": PRIVATE, "reply": None})  # Its error quotes the input.
    with pytest.raises(ValueError, match="Neelam"):
        await _chat(settings, *langsmith_server, test_data=False, calls=[bad])
    # The client sends in the background, and the failed chat did not reach the flush.
    for _ in range(50):
        sent = b"".join(body for _, body in langsmith_server[1]).decode("utf8", "replace")
        if "ValidationError" in sent:
            break
        await asyncio.sleep(0.1)
    assert "ValidationError" in sent
    assert "Neelam" not in sent


async def test_a_demo_trace_has_the_conversation(settings, langsmith_server):
    sent = await _chat(settings, *langsmith_server, test_data=True, calls=_calls())
    assert PRIVATE in sent and "Veg Dum Biryani" in sent


async def test_checkout_is_never_traced(settings, langsmith_server, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    sent = await _chat(settings, *langsmith_server, test_data=True, calls=[
        _route("instamart"), ("add_to_cart", {"key": "product:s2", "quantity": 1}),
        _result(checkout_requested=True)])
    assert "instamart_agent" in sent
    for step in ("prepare_review", "await_approval", "revalidate", "execute"):
        assert step not in sent
    assert not langsmith.utils.tracing_is_enabled()  # So approving traces nothing either.


@pytest.mark.parametrize("off", [{"langsmith_api_key": SecretStr("")},
                                 {"langsmith_tracing": False}])
async def test_tracing_can_be_off(settings, langsmith_server, off):
    assert await _chat(settings, *langsmith_server, test_data=True, calls=_calls(), **off) == ""
