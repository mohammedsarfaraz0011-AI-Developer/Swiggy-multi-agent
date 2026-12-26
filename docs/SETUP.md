# Setup

Start with the demo, which uses test data. Live mode is optional and covered below. Commands are for **Windows PowerShell**, run from the project folder. On macOS or Linux, use `.venv/bin/python` and forward slashes. `start.ps1` is Windows only, and the project hasn't been tested on other systems.

## 1. Get the prerequisites

| Need | Why | Check |
|---|---|---|
| Python 3.11 | Backend | `python --version` |
| Node.js 20.9 or newer | Web app | `node --version` |
| OpenAI API key | Every agent uses it | [Create a key](https://platform.openai.com/api-keys) |
| LangSmith API key (optional) | See traces, tokens and time | [Sign in](https://smith.langchain.com) |

## 2. Install

```powershell
git clone https://github.com/mohammedsarfaraz0011-AI-Developer/Swiggy-multi-agent.git
cd Swiggy-multi-agent
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix web install
```

## 3. Create your settings file

```powershell
New-Item .env -Value "OPENAI_API_KEY="
```

This creates `.env`. Open it and paste your OpenAI key after `OPENAI_API_KEY=`. Add a `LANGSMITH_API_KEY=` line if you want traces. Every other setting is optional and has a default.

`.env` is in `.gitignore`. Never commit it, and never paste a real key into an issue or a screenshot.

## 4. Run the demo

```powershell
.venv\Scripts\python tests\demo.py
```

Open **http://127.0.0.1:3100**. This one command starts the backend and the web app. The header shows **Demo with test data**. Press Ctrl+C to stop.

The demo uses the real model, agents and checkout, but every Swiggy call goes to a fake server. No Swiggy login is loaded.

## 5. Check that it works

| Try this | You should see |
|---|---|
| Choose an address, then press **Order in** | The Food agent replies with dish cards |
| Add a dish, then press **Review order** | A review card with the full bill and an expiry timer |
| Press **Approve** | "Confirmed with test data. No real order." and an order ID starting with `MOCK` |
| Type `I need 1 liter of milk` | The Instamart agent replies with two pack sizes |
| Press **Eat out** | The Dineout agent replies with two restaurants |

## Live mode (optional)

> **Live mode can place real orders, and they can't be cancelled from this app.** It hasn't completed a live request yet: login works, but Swiggy currently refuses the requests after it.

1. Add Swiggy's servers to Cursor's `mcp.json`, in the `.cursor` folder of your home folder. The app reads the addresses from there and never changes the file:

   ```json
   {
     "mcpServers": {
       "swiggy-food": { "url": "https://mcp.swiggy.com/food" },
       "swiggy-instamart": { "url": "https://mcp.swiggy.com/im" },
       "swiggy-dineout": { "url": "https://mcp.swiggy.com/dineout" }
     }
   }
   ```

2. Log in to each service. Your browser opens Swiggy's own page, and each command ends with a list of tools:

   ```powershell
   .venv\Scripts\python langgraph_orchestrator.py login food
   .venv\Scripts\python langgraph_orchestrator.py login instamart
   .venv\Scripts\python langgraph_orchestrator.py login dineout
   ```

3. Start the app, then open **http://127.0.0.1:3000**:

   ```powershell
   powershell -ExecutionPolicy Bypass -File start.ps1
   ```

4. Compare the cart in the app with the Swiggy app. Only when they match, set `TRANSACTIONS_ENABLED=true` in `.env` and restart to allow real orders.

To chat in the terminal instead of the browser:

```powershell
.venv\Scripts\python langgraph_orchestrator.py
```

## Host the demo (optional)

Only the test-data demo can be hosted. Live mode has one Swiggy login and no user accounts, so keep it on your own computer.

**Backend on Render** (Web Service, Python, root directory empty, one instance):

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt` |
| Start command | `python tests/demo.py api` |
| `OPENAI_API_KEY` | Your key |
| `WEB_ORIGIN` | The web app's exact address, such as `https://your-app.vercel.app` |

**Web app on Vercel** (root directory `web`): set `NEXT_PUBLIC_API_URL` to the Render address, then deploy.

All visitors share one test account, cart and address list, so don't enter real personal details. Anyone with the link uses your OpenAI credit, so set a spending limit on the key. Orders and chats are lost when the server restarts.

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| "OPENAI_API_KEY is empty in .env" | Add the key to `.env`, then start the demo again |
| "Install the web app first" | Run `npm --prefix web install` |
| "Port 3100 is in use" or "Port 8100 is in use" | The demo is already open in another window. Close that one first |
| "Choose a delivery address at the top first, then ask me again" | Food and grocery searches need an address. Choose one in the header |
| "Log in to Swiggy Food first" | Run the login command shown in the message |
| "Real orders are switched off" | `TRANSACTIONS_ENABLED` is `false`. This is the safe default |
| The Approve button no longer works | The bill expires after five minutes. Press **Review order** again |
| A table offer is greyed out | It needs prepayment. Book it in the Swiggy app, or choose a free slot |
| No traces in LangSmith | Check `LANGSMITH_API_KEY`, and that `LANGSMITH_TRACING` isn't `false`, then restart |
