# Food Stori: a multi-agent assistant for Swiggy

> Order food, buy groceries and book a table from one chat. A LangGraph orchestrator picks the right specialist agent, and nothing is ordered until you approve the bill.

![Ordering a biryani in Food Stori: the Food agent finds dishes, the cart shows the full bill, and the order is confirmed after approval](docs/demo.gif)

*Recorded with test data. No real order was placed.*

## Features

- **One chat for three jobs.** Ask for dinner, groceries or a table in plain words.
- **Automatic routing.** An orchestrator reads each message and hands it to the Food, Instamart, Dineout or Address agent.
- **Results you can click.** Replies come back as cards with prices, options and time slots.
- **You approve every order.** A review card shows the items, fees, address and payment method before anything is placed.
- **Limits enforced in code.** No order above ₹500, cash on delivery and free table bookings only. An approval expires after 5 minutes and works once.
- **Traced in LangSmith.** See the route, tool calls, tokens and time of every chat. Live chats are sent without any text, and checkout is never traced.

## Tech Stack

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

## How It Works

![System architecture: the web chat sends a message through FastAPI to the LangGraph orchestrator, which routes it to one of four agents. Agents reach Swiggy through an MCP gateway. The Approve button starts a separate checkout workflow that uses no model.](docs/images/architecture.png)

1. The **orchestrator** makes one small model call to decide who should handle the message.
2. The chosen **agent** calls its own tools and returns a short reply with cards. Names and prices on the cards come from Swiggy's results, not from the model.
3. You build the cart and open the **review card**, which shows the full bill.
4. When you press **Approve**, a **checkout workflow** written in plain code reads the cart again and places the order once. If anything changed, you get a new bill to approve.

More detail: [How it works](docs/HOW_IT_WORKS.md) · [Architecture](docs/ARCHITECTURE.md) · [Tracing, cost and tests](docs/OBSERVABILITY.md) · [Full setup](docs/SETUP.md)

## Screenshots

**Home**

![Home screen with three choices, Order in, Stock up and Eat out, an address picker and the cart](docs/screenshots/01-home.png)

**Food: from search to confirmed order**

![Dish cards from the Food agent, each with a price and an Add to cart button](docs/screenshots/02-food-results.png)

| Cart | Review and approve | Confirmed |
|---|---|---|
| ![Food cart with one biryani and a total of ₹412](docs/screenshots/03-food-cart.png) | ![Review card with items, fees, address, payment method and the Approve button](docs/screenshots/04-review-order.png) | ![Confirmed with test data, order ID MOCK-F1](docs/screenshots/05-order-confirmed.png) |

**Groceries and table booking**

| Instamart agent | Dineout agent |
|---|---|
| ![Two milk packs, 1 litre at ₹56 and 500 ml at ₹29](docs/screenshots/06-grocery-results.png) | ![Two Italian restaurants with rating, distance and a See times button](docs/screenshots/08-dineout-results.png) |
| ![Grocery cart with a total of ₹72](docs/screenshots/07-grocery-cart.png) | ![Confirmed free table for two at 9 PM](docs/screenshots/09-booking-confirmed.png) |

**The agent trace in LangSmith**

![The Food agent's model calls and tools, with time and tokens for each](docs/images/trace-food-agent.png)

## Results

**Routing:** 35 of 35 messages sent to the right agent in the router evaluation of 25 December 2026, including Hinglish and unclear requests.

**Cost and speed:** single runs in LangSmith, with test data and `gpt-4.1-mini`.

| Request | Agent | Model calls | Tokens | Time | Cost |
|---|---|---:|---:|---:|---:|
| "Find me biryani for delivery" | Food | 5 | 4,979 | 7.93 s | $0.002 |
| "I need 1 liter of milk" | Instamart | 4 | 2,997 | 7.90 s | $0.0015 |
| "Book an Italian table for 2 in Jubilee Hills" | Dineout | 3 | 2,008 | 5.01 s | not captured |
| "I need milk, eggs and bread" (no address set) | Instamart | 1 | 631 | 2.04 s | $0.0003 |

About 98 to 99% of the time in the three full searches is the model itself. The tools answer in about 0.01 s because this is test data, so live Swiggy calls will take longer.

## Getting Started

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

## Environment Variables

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

## Usage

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

## More Demos

| Groceries | Table booking |
|---|---|
| ![Adding milk to the cart and approving a ₹72 order](docs/groceries.gif) | ![Booking a 9 PM table for two](docs/dineout.gif) |

## Folder Structure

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

## Design Decisions

- **An orchestrator with specialists, not one large agent.** Each agent sees only its own tools, so a grocery request never carries restaurant tools. The trade-off is one extra model call for routing, about 630 tokens and 1.5 to 2 seconds.
- **The model can't place an order.** The ordering tools are never given to an agent, and typing "yes" in chat only opens the bill. The trade-off is one more click.
- **An order is never sent twice.** If Swiggy's answer is unclear, the app checks the order history and otherwise asks you to check the Swiggy app. The trade-off is that some orders need a manual look.
- **Cash on delivery and free bookings only.** This version handles no payments. Prepaid offers must be completed in the Swiggy app.

## Status and Limitations

- **Working on test data.** Food, groceries, dineout, addresses and checkout all run end to end on a fake Swiggy server.
- **Not yet proven on live Swiggy.** Login works for all three services, but Swiggy currently refuses the requests that follow it, so no live order has been placed.
- Chat threads are lost when the backend restarts. PostgreSQL for saved threads is planned, and pgvector if long-term memory is needed.
- Built for one user on their own computer. There are no accounts or hosting.
- UPI, paid tables, coupons, live order tracking and cancelling an order are not built.

## Contributing

Pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). For big changes, open an issue first.

## License

[MIT](LICENSE)

## Author

**Mohammed Sarfaraz Khan**, AI Developer, Hyderabad

- LinkedIn: [mohammed-sarfaraz-khan](https://www.linkedin.com/in/mohammed-sarfaraz-khan-3406a721a/)
- GitHub: [@mohammedsarfaraz0011-AI-Developer](https://github.com/mohammedsarfaraz0011-AI-Developer)

---

*An independent portfolio project. Not affiliated with or endorsed by Swiggy. Swiggy, Instamart and Dineout are trademarks of their owner.*
