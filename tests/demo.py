"""Food Stori on the fake Swiggy, for recording a demo. It costs a little OpenAI use:

    .venv\\Scripts\\python tests\\demo.py

With a LangSmith key, whole chats are traced, so do not type real personal details here.

Nothing here can reach Swiggy: no login is loaded and every tool call goes to `FakeSwiggy`. It has
its own ports and a throwaway ledger, so a live copy of the app can stay open. The app labels itself
as test data whenever it is not connected to Swiggy.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from fake_swiggy import FakeSwiggy  # noqa: E402

from langgraph_orchestrator import Services, create_app  # noqa: E402
from swiggy_sub_agents import Settings, load_settings  # noqa: E402

HOST, WEB_PORT, API_PORT = "127.0.0.1", 3100, 8100


def demo_services(settings: Settings, folder: Path) -> Services:
    """The real agents and checkout, on a pretend Swiggy account and an empty ledger."""
    demo = settings.model_copy(update={
        "transactions_enabled": True,  # Safe here: "orders" only go to the fake.
        "ledger_path": folder / "demo.sqlite3",
        "web_origin": f"http://{HOST}:{WEB_PORT}",
        "api_host": HOST, "api_port": API_PORT,
    })
    return Services(demo, FakeSwiggy().servers.__getitem__)


def start_web() -> subprocess.Popen:
    """Run the web app from source, pointed at the demo backend. The live build is not touched."""
    node = shutil.which("node")
    next_cli = ROOT / "web" / "node_modules" / "next" / "dist" / "bin" / "next"
    if not node or not next_cli.exists():
        sys.exit("Install the web app first: npm --prefix web install")
    return subprocess.Popen(
        [node, str(next_cli), "dev", "-H", HOST, "-p", str(WEB_PORT)], cwd=ROOT / "web",
        env=os.environ | {"NEXT_PUBLIC_API_URL": f"http://{HOST}:{API_PORT}"})


def stop_web(web: subprocess.Popen) -> None:
    """Next.js runs in child processes, so on Windows the whole tree has to be stopped."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(web.pid)], capture_output=True)
    else:
        web.terminate()
    web.wait(timeout=10)


def main() -> None:
    settings = load_settings()
    if not settings.openai_api_key.get_secret_value():
        sys.exit("OPENAI_API_KEY is empty in .env. The demo uses the real model.")
    for port in (WEB_PORT, API_PORT):
        with socket.socket() as probe:
            if probe.connect_ex((HOST, port)) == 0:
                sys.exit(f"Port {port} is in use. Is the demo already open in another window?")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        services = demo_services(settings, Path(folder))
        app = create_app(services)
        web = start_web()
        print(f"\nDEMO WITH TEST DATA. No real orders. Open http://{HOST}:{WEB_PORT}\n"
              f"LangSmith tracing is {'on' if services.tracing else 'off (no key in .env)'}. "
              "Press Ctrl+C to stop.\n")
        try:
            uvicorn.run(app, host=HOST, port=API_PORT, log_level="warning")
        except KeyboardInterrupt:
            pass
        finally:
            stop_web(web)


if __name__ == "__main__":
    main()
