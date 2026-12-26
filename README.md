# Food Stori: a multi-agent assistant for Swiggy

> Order food, buy groceries and book a table from one chat. A LangGraph orchestrator picks the right specialist agent, and nothing is ordered until you approve the bill.

![Ordering a biryani in Food Stori: the Food agent finds dishes, the cart shows the full bill, and the order is confirmed after approval](docs/demo.gif)

*Recorded with test data. No real order was placed.*

**Contents:** [About](#-about-the-project) · [Tech Stack](#-tech-stack) · [Architecture](#%EF%B8%8F-system-architecture) · [LangGraph and LangChain](#-built-with-langgraph-and-langchain) · [Demo Walkthrough](#-demo-walkthrough) · [Results](#-results) · [Getting Started](#-getting-started) · [Status](#-status-and-limitations)

## 💫 About the Project

**The problem.** Dinner, groceries and a restaurant table are three separate journeys, each with its own search, cart and checkout. One large AI agent could cover all three, but it would carry every tool on every request: more tokens, slower replies and more ways to pick the wrong tool. And nobody wants an AI to spend their money without asking.

**The solution.** Food Stori is one chat backed by small specialist agents. You say what you want in plain words. An orchestrator picks the right agent, the agent searches Swiggy through MCP and shows real choices as cards, and you approve the full bill before anything is ordered.

**What makes it safe.** The language model finds things but can't buy them. Ordering is a separate workflow in plain code that starts only from the Approve button.

## ✨ Features

- **One chat for three jobs.** Ask for dinner, groceries or a table in plain words.
- **Automatic routing.** An orchestrator reads each message and hands it to the Food, Instamart, Dineout or Address agent.
- **Results you can click.** Replies come back as cards with prices, options and time slots.
- **You approve every order.** A review card shows the items, fees, address and payment method before anything is placed.
- **Limits enforced in code.** No order above ₹500, cash on delivery and free table bookings only. An approval expires after 5 minutes and works once.
- **Traced in LangSmith.** See the route, tool calls, tokens and time of every chat. Live chats are sent without any text, and checkout is never traced.

## 💻 Tech Stack

![Python](https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54) ![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi) ![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langgraph&logoColor=white) ![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white) ![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=for-the-badge) ![MCP](https://img.shields.io/badge/MCP-000000?style=for-the-badge&logo=modelcontextprotocol&logoColor=white) ![LangSmith](https://img.shields.io/badge/LangSmith-1C3C3C?style=for-the-badge) ![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white) ![SQLite](https://img.shields.io/badge/sqlite-%2307405e.svg?style=for-the-badge&logo=sqlite&logoColor=white) ![Next.js](https://img.shields.io/badge/Next-black?style=for-the-badge&logo=next.js&logoColor=white) ![React](https://img.shields.io/badge/react-%2320232a.svg?style=for-the-badge&logo=react&logoColor=%2361DAFB) ![TypeScript](https://img.shields.io/badge/typescript-%23007ACC.svg?style=for-the-badge&logo=typescript&logoColor=white) ![CSS3](https://img.shields.io/badge/css3-%231572B6.svg?style=for-the-badge&logo=css3&logoColor=white) ![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white) ![Git](https://img.shields.io/badge/git-%23F05033.svg?style=for-the-badge&logo=git&logoColor=white)

| Part | Used |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript |
| Backend | Python 3.11, FastAPI, Pydantic |
| Orchestration | LangGraph |
| Agents | LangChain `create_agent`: Food, Instamart, Dineout and Address |
| Model | OpenAI `gpt-4.1-mini` |
| Tools | Swiggy's MCP servers, through one gateway that blocks unlisted tools |
| Storage | SQLite for approvals. Chat threads are kept in memory |
| Tracing | LangSmith |
| Tests | pytest against a fake Swiggy, and a 35-message router evaluation |

## 🏗️ System Architecture

![System architecture: the web chat sends a message through FastAPI to the LangGraph orchestrator, which routes it to one of four agents. Agents reach Swiggy through an MCP gateway. The Approve button starts a separate checkout workflow that uses no model.](docs/images/architecture.png)

| Layer | What it does |
|---|---|
| **Web chat** | Shows messages, result cards, carts and the review card |
| **Orchestrator** | Makes one small model call to pick the agent, or replies directly |
| **Four agents** | Food, Instamart, Dineout and Address. Each has its own prompt and tools |
| **Checkout workflow** | Shows the bill, waits for Approve, reads the cart again, then places the order once |
| **MCP gateway** | Connects to Swiggy's three MCP servers and blocks any tool that isn't listed |
| **Approval ledger** | SQLite record of each bill, its status and order number |
| **LangSmith** | Traces the route, tools, tokens and time of each chat |

Names and prices on the cards come from Swiggy's results, not from the model. The full design, with every tool and the order states, is in [Architecture](docs/ARCHITECTURE.md).

## 🧩 Built with LangGraph and LangChain

**LangGraph** decides what runs next. There are two graphs:

- **Chat graph:** `orchestrator` sends each message to `food_agent`, `instamart_agent`, `dineout_agent` or `address_agent`. Two requests in one message run one after the other.
- **Checkout graph:** `prepare_review`, `await_approval`, `revalidate`, `execute`. It pauses with `interrupt()` until you press Approve, and uses no model.

**LangChain** runs the agents. One `create_agent` factory builds all four, each with its own prompt and tools.

| Feature | Used for |
|---|---|
| `StateGraph` with conditional edges | Routing between agents |
| `InMemorySaver` and `thread_id` | Keeping each conversation separate |
| `interrupt()` and `Command(resume=...)` | Human approval before an order |
| `get_stream_writer()` | Live progress in the chat |
| `with_structured_output` and `ToolStrategy` | Typed answers instead of free text |
| `MCPAdapter` and `StructuredTool` | Swiggy's MCP tools, wrapped so the model never sees an address ID |

The full explanation is in [Built with LangGraph and LangChain](docs/LANGGRAPH_AND_LANGCHAIN.md).

## 🎬 Demo Walkthrough

These are the steps from the demo recording. Everything shown is test data.

![Home screen with three choices, Order in, Stock up and Eat out, an address picker and the cart](docs/screenshots/01-home.png)

### 1. Order food

Press **Order in** or type "Find me biryani for delivery". The orchestrator sends it to the **Food agent**, which calls `search_restaurants`, then `get_restaurant_menu`, and replies with dish cards.

![Dish cards from the Food agent, each with a price and an Add to cart button](docs/screenshots/02-food-results.png)

Add the biryani, check the ₹412 bill and approve it. Only then is the order placed.

| Cart | Review and approve | Confirmed |
|---|---|---|
| ![Food cart with one biryani and a total of ₹412](docs/screenshots/03-food-cart.png) | ![Review card with items, fees, address, payment method and the Approve button](docs/screenshots/04-review-order.png) | ![Confirmed with test data, order ID MOCK-F1](docs/screenshots/05-order-confirmed.png) |

### 2. Buy groceries

Type "I need 1 liter of milk". The **Instamart agent** calls `search_products` and offers two pack sizes. The 1 litre pack comes to ₹72 with the handling fee.

![Adding milk to the cart and approving a ₹72 order](docs/groceries.gif)

| Results | Cart |
|---|---|
| ![Two milk packs, 1 litre at ₹56 and 500 ml at ₹29](docs/screenshots/06-grocery-results.png) | ![Grocery cart with a total of ₹72](docs/screenshots/07-grocery-cart.png) |

### 3. Book a table

Press **Eat out**, which asks for an Italian table for two in Jubilee Hills. The **Dineout agent** finds two restaurants. Pick a free 9 PM slot, review and approve. Prepaid offers can't be selected.

![Booking a 9 PM table for two](docs/dineout.gif)

| Results | Confirmed |
|---|---|
| ![Two Italian restaurants with rating, distance and a See times button](docs/screenshots/08-dineout-results.png) | ![Confirmed free table for two at 9 PM](docs/screenshots/09-booking-confirmed.png) |

### 4. See what the agent did

Each message creates one trace in LangSmith. This one shows the biryani request: the route, each model call and tool, and the tokens and time for each step.

![Following the biryani request through its trace in LangSmith](docs/tracing.gif)

More detail: [How it works](docs/HOW_IT_WORKS.md) · [Tracing, cost and tests](docs/OBSERVABILITY.md)

## 📊 Results

**Routing:** 35 of 35 messages sent to the right agent in the router evaluation of 25 December 2026, including Hinglish and unclear requests.

**Tests:** 90 of 90 passed on a clean install on 26 December 2026. They cover the agents' tools, carts, checkout, safety rules and tracing, all against a fake Swiggy.

**Cost and speed:** single runs in LangSmith, with test data and `gpt-4.1-mini`.

| Request | Agent | Model calls | Tokens | Time | Cost |
|---|---|---:|---:|---:|---:|
| "Find me biryani for delivery" | Food | 5 | 4,979 | 7.93 s | $0.002 |
| "I need 1 liter of milk" | Instamart | 4 | 2,997 | 7.90 s | $0.0015 |
| "Book an Italian table for 2 in Jubilee Hills" | Dineout | 3 | 2,008 | 5.01 s | not captured |
| "I need milk, eggs and bread" (no address set) | Instamart | 1 | 631 | 2.04 s | $0.0003 |

About 98 to 99% of the time in the three full searches is the model itself. The tools answer in about 0.01 s because this is test data, so live Swiggy calls will take longer.

## 🚀 Getting Started

> **This repository holds the documentation for now. The source code isn't published here yet**, so the steps below need a copy of the project folder.

### Prerequisites

- Python 3.11 and Node.js 20.9 or newer
- An [OpenAI API key](https://platform.openai.com/api-keys)
- Optional: a [LangSmith API key](https://smith.langchain.com) for tracing

You don't need a Swiggy account for the demo.

### Run the demo (Windows PowerShell)

From the project folder:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
npm --prefix web install
Copy-Item .env.example .env        # then add your OPENAI_API_KEY
.venv\Scripts\python tests\demo.py
```

Open **http://127.0.0.1:3100**. Press Ctrl+C to stop. The demo runs the real agents and checkout on a fake Swiggy, so no real order is possible. It uses a little of your OpenAI credit.

Live mode, the terminal version and troubleshooting are in [docs/SETUP.md](docs/SETUP.md).

## 🔑 Environment Variables

Put these in `.env`. Never commit that file.

| Variable | Purpose | Default |
|---|---|---|
| `OPENAI_API_KEY` | Runs the orchestrator and the agents. **Required** | |
| `OPENAI_MODEL` | Model used by every agent | `gpt-4.1-mini` |
| `TRANSACTIONS_ENABLED` | `true` lets an approved order become a real one | `false` |
| `MAX_ORDER_PAISE` | Highest order total, in paise | `50000` (₹500) |
| `LANGSMITH_API_KEY` | Turns on tracing | |
| `LANGSMITH_TRACING` | `false` turns tracing off, even with a key | `true` |
| `LANGSMITH_ENDPOINT` | LangSmith API address | `https://api.smith.langchain.com` |
| `LANGSMITH_AGENT_ID` | Agent name that traces appear under | `swiggy-agent` |
| `LANGSMITH_AGENT_ENVIRONMENT` | Environment label on traces | `local` |

## 💬 Usage

1. Choose a delivery address at the top.
2. Press **Order in**, **Stock up** or **Eat out**, or type your own message.
3. Add an item to the cart, or pick a time slot.
4. Press **Review order**, check the bill, then approve or cancel.

Example:

```text
You:        I need 1 liter of milk
Food Stori: I found toned milk available in both 500 ml and 1 liter packs.
            [Sample Toned Milk, 1 ltr, ₹56]  [Sample Toned Milk, 500 ml, ₹29]
```

## 📁 Folder Structure

```text
swiggy_multi_agent/
├── langgraph_orchestrator.py   # Routing graph, checkout graph, API and terminal app
├── swiggy_sub_agents.py        # MCP gateway, tool policy, ledger, prompts and the four agents
├── web/                        # Next.js app
│   ├── app/                    # Page, layout and styles
│   ├── components/             # Cards, cart panel and review card
│   └── lib/                    # API client and types generated from the backend
├── tests/                      # Fake Swiggy, safety tests and demo mode
│   └── evals/router_eval.py    # Router evaluation with the real model
├── scripts/export_openapi.py   # Exports the API schema for the web types
├── start.ps1                   # Builds and starts the live app on Windows
└── requirements.txt
```

## 🧠 Design Decisions

- **An orchestrator with specialists, not one large agent.** Each agent sees only its own tools, so a grocery request never carries restaurant tools. The trade-off is one extra model call for routing, about 630 tokens and 1.5 to 2 seconds.
- **The model can't place an order.** The ordering tools are never given to an agent, and typing "yes" in chat only opens the bill. The trade-off is one more click.
- **An order is never sent twice.** If Swiggy's answer is unclear, the app checks the order history and otherwise asks you to check the Swiggy app. The trade-off is that some orders need a manual look.
- **Cash on delivery and free bookings only.** This version handles no payments. Prepaid offers must be completed in the Swiggy app.

## 🚧 Status and Limitations

- **Working on test data.** Food, groceries, dineout, addresses and checkout all run end to end on a fake Swiggy server.
- **Not yet proven on live Swiggy.** Login works for all three services, but Swiggy currently refuses the requests that follow it, so no live order has been placed.
- Chat threads are lost when the backend restarts. PostgreSQL for saved threads is planned, and pgvector if long-term memory is needed.
- Built for one user on their own computer. There are no accounts or hosting.
- UPI, paid tables, coupons, live order tracking and cancelling an order are not built.

## 🤝 Contributing

Pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). For big changes, open an issue first.

## 📄 License

[MIT](LICENSE)

## 👤 Author

**Mohammed Sarfaraz Khan**, AI Developer, Hyderabad

- LinkedIn: [sarfaraz-khan](https://www.linkedin.com/in/sarfaraz-khan-3406a721a/)
- Instagram: [sarfarazkhan.16](https://www.instagram.com/sarfarazkhan.16/)
- GitHub: [@mohammedsarfaraz0011-AI-Developer](https://github.com/mohammedsarfaraz0011-AI-Developer)

---

*An independent portfolio project. Not affiliated with or endorsed by Swiggy. Swiggy, Instamart and Dineout are trademarks of their owner.*
