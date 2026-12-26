"""Write the API schema, from which the web app's types are generated."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from langgraph_orchestrator import Services, create_app  # noqa: E402
from swiggy_sub_agents import Settings  # noqa: E402

with tempfile.TemporaryDirectory() as folder:
    settings = Settings(_env_file=None, openai_api_key="",
                        ledger_path=Path(folder) / "ledger.sqlite3")
    app = create_app(Services(settings))
    Path(sys.argv[1]).write_text(json.dumps(app.openapi(), indent=1), encoding="utf8")
