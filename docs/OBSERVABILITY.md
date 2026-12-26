# Tracing, cost and tests

Every chat message creates one trace in LangSmith, named `food_stori`. It shows which agent ran, which tools it called, how long each step took and how many tokens it used.

![Following the biryani request in LangSmith](tracing.gif)

## Turn it on

```ini
LANGSMITH_API_KEY=your-langsmith-key
```

Restart the app, send a message, then open `swiggy-agent` in LangSmith. The other settings already have the right values. `LANGSMITH_TRACING=false` turns tracing off.

## What is sent

| Mode | Sent to LangSmith |
|---|---|
| Demo with test data | The whole conversation, so answers can be evaluated. Don't type real personal details |
| Live | Names of agents and tools, timing, token counts and error types. No text |
| Checkout, in any mode | Nothing |

![The list of traces shows the input, the agent that handled it and the latency](images/traces-list.png)

## Measured runs

Single runs on 25 December 2026, with test data and `gpt-4.1-mini`.

| Request | Model calls | Tokens | Time | Model share of time | Cost |
|---|---:|---:|---:|---:|---:|
| Biryani search | 5 | 4,979 | 7.93 s | 99% | $0.002 |
| Milk search | 4 | 2,997 | 7.90 s | 99% | $0.0015 |
| Table search | 3 | 2,008 | 5.01 s | 98% | not captured |
| No address set | 1 | 631 | 2.04 s | 99% | $0.0003 |

At $0.002 each, one US dollar covers about 500 searches like the biryani one.

These are single runs, not averages. Earlier development runs in the same project ranged from 1.65 s to 10.52 s.

### Where the biryani request spent its time

| Step | Time | Tokens |
|---|---:|---:|
| Orchestrator: model | 1.46 s | 629 |
| Food agent: model | 1.00 s | 644 |
| Tool: `search_restaurants` | 0.00 s | |
| Food agent: model | 1.14 s | 890 |
| Tool: `get_restaurant_menu` | 0.01 s | |
| Food agent: model | 2.01 s | 1,302 |
| Food agent: model | 2.25 s | 1,514 |
| **Whole request** | **7.93 s** | **4,979** |

![The Food agent's steps in LangSmith](images/trace-food-agent.png)

## What the traces show

- **The model is the bottleneck.** Tools took about 0.01 s because this is test data. Live Swiggy calls will add network time.
- **Routing is cheap but not free.** It costs about 630 tokens and 1.5 to 2 seconds per message.
- **Stopping early saves money.** With no address set, the request ended after one model call.
- **Clicks cost no tokens.** Cart, review and approval clicks created no agent runs.
- **There is room to speed up.** The biryani and milk runs each end with two model calls in a row and no tool between them. If they can be merged, a reply could be about 2 seconds faster.

## Router evaluation

`tests/evals/router_eval.py` sends 35 messages to the real model and compares the chosen agent with the expected one. The set covers plain requests, Hinglish, follow-ups such as "make it two", two requests in one message, and unclear or unsupported ones.

```powershell
.venv\Scripts\python tests\evals\router_eval.py
```

Result on 25 December 2026: **35 of 35 correct**. Run it again after any prompt change. It costs a little OpenAI credit.

## Automated tests

The tests run the real gateway, agents' tools and checkout against a fake Swiggy, so they never contact Swiggy.

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check .
```

The safety tests cover the cases that could cost money:

| Case | Expected |
|---|---|
| "Yes" typed in chat | Opens the bill and orders nothing |
| Double click on Approve | One order |
| Price changed after the bill was shown | A new bill to approve |
| Expired approval | Nothing is sent |
| No reply from Swiggy | Marked unknown and never repeated |
| Restart during an order | Never sent again |
| Total above ₹500, or unreadable | Refused |
| Instructions hidden in Swiggy's results | No order |

Next: [Architecture](ARCHITECTURE.md) · [Setup](SETUP.md)
