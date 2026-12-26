# Architecture

Food Stori splits the work in two. **Agents find things**, which needs a language model. **Plain code places orders**, and only after the user presses Approve.

## System overview

![System architecture with numbered steps from the user's message to the final confirmation](images/architecture.png)

Follow the numbers:

1. You send a message in the web chat.
2. FastAPI passes it to the orchestrator, which loads the conversation by its `thread_id`.
3. The orchestrator routes the message to one agent, or to two in turn if you asked for two things.
4. The agent calls its tools through the MCP gateway.
5. The reply and result cards stream back to the chat.
6. You check the bill on the review card and approve it.
7. The checkout workflow reads the cart again and places the order once. No model takes part.
8. You get the final confirmation.

<details>
<summary>The same diagram as text (Mermaid)</summary>

```mermaid
flowchart TB
    U([User]) <--> W[Web chat<br/>Next.js]
    W -->|message| API[FastAPI]
    API --> O[LangGraph orchestrator]
    O --> FA[Food agent] & IA[Instamart agent] & DA[Dineout agent] & AA[Address agent]
    API -->|Approve| C[Checkout workflow<br/>no model]
    FA & IA & DA & AA --> G[MCP gateway<br/>tool policy]
    C --> G
    G <--> FS[(Food MCP server)] & IS[(Instamart MCP server)] & DS[(Dineout MCP server)]
    O <--> T[(Chat threads<br/>in memory)]
    C <--> L[(Approval ledger<br/>SQLite)]
    O -.-> LS[LangSmith]
```

</details>

## Who does what

| Component | Job | Must not |
|---|---|---|
| Next.js web app | Shows messages, cards, carts and the review card | Hold keys or calculate totals |
| FastAPI | API, session token and the approval endpoint | Contain agent logic |
| Orchestrator | One model call that picks the route | Use tools |
| Agents | Understand the request and choose search and cart tools | See an ordering tool |
| Checkout workflow | Bill, approval, final check, placing the order | Use a model |
| MCP gateway | Connections, tool policy and errors | Decide business flow |
| Swiggy | The real carts, prices, stock and orders | |

## Agents and their tools

These are the only tools a model can call.

| Agent | Swiggy search tools | Tools written in this project |
|---|---|---|
| Food | `search_restaurants`, `search_menu`, `get_restaurant_menu` | `view_cart`, `add_to_cart`, `set_cart_quantity` |
| Instamart | `search_products`, `your_go_to_items` | `view_cart`, `add_to_cart`, `set_cart_quantity` |
| Dineout | `search_restaurants_dineout`, `get_available_slots` | |
| Address | | `list_addresses`, `create_address`, `update_address`, `delete_address` |

- The cart tools read Swiggy's cart first, merge the change in code, then read it again. Removing something in chat needs your confirmation.
- The address tools only prepare a change. It is saved after you press the button. Swiggy has no edit tool, so an update saves the new address and then deletes the old one.
- The model picks an item by its key. Code fills in the name, price and rating from Swiggy's result and drops any key it doesn't know.

The ordering tools `place_food_order`, `checkout` and `book_table` belong to the checkout workflow alone.

## The MCP gateway

| Service | Server |
|---|---|
| Food, and saved addresses | `https://mcp.swiggy.com/food` |
| Instamart | `https://mcp.swiggy.com/im` |
| Dineout | `https://mcp.swiggy.com/dineout` |

- **Deny by default.** Every tool has a class: read, cart, address or transaction. A tool that isn't listed is blocked and logged.
- **Retries only for reads.** Searches retry for up to 30 seconds. Cart and address changes and orders are sent once.
- **Safe logs.** A log line has the server, tool, argument names, time and status, never the values.

## A search, step by step

The biryani request from the demo, with the token count of each model call:

```mermaid
sequenceDiagram
    actor U as You
    participant O as Orchestrator
    participant F as Food agent
    participant S as Swiggy tools
    U->>O: Find me biryani for delivery
    Note over O: Model call 1, 629 tokens
    O->>F: Route: food
    Note over F: Model call 2, 644 tokens
    F->>S: search_restaurants
    S-->>F: Restaurants
    Note over F: Model call 3, 890 tokens
    F->>S: get_restaurant_menu
    S-->>F: Dishes and prices
    Note over F: Model calls 4 and 5, 1,302 and 1,514 tokens
    F-->>U: Short reply and dish cards
```

Token use rises with each call because the agent also reads the results found so far.

## The approval gate

Checkout is a second LangGraph graph: `prepare_review`, `await_approval`, `revalidate`, `execute`. It pauses at `await_approval` until the button is pressed. A waiting bill never blocks the chat.

```mermaid
stateDiagram-v2
    [*] --> PENDING: Review order
    PENDING --> APPROVED: Approve
    PENDING --> REJECTED: Cancel
    PENDING --> EXPIRED: 5 minutes pass
    APPROVED --> SUPERSEDED: bill changed, show a new one
    APPROVED --> EXECUTING: bill is the same
    EXECUTING --> SUCCEEDED: Swiggy confirms
    EXECUTING --> FAILED: Swiggy refuses
    EXECUTING --> UNKNOWN: no clear answer
    UNKNOWN --> SUCCEEDED: you say it was placed
    UNKNOWN --> FAILED: you say it was not
```

This shows the main path. Each approval is a row in SQLite, so it survives a restart. It matches one exact bill and works once. While an order is `UNKNOWN`, the app won't place another one with that service.

## Storage

| Data | Where | Kept after a restart |
|---|---|---|
| Chat threads | Memory, with LangGraph's `InMemorySaver` | No |
| Approvals and order numbers | SQLite, `ledger.sqlite3` | Yes |
| Carts, prices, stock and addresses | Swiggy. Read fresh, never trusted from the chat | Yes, in Swiggy |

**Planned:** PostgreSQL for saved chat threads, and pgvector if long-term memory by meaning is needed. Neither is in the code today.

## Signing in to live Swiggy services

The demo doesn't need this. For live services, the `login` command opens Swiggy's own page and uses OAuth 2.1 with PKCE:

```mermaid
sequenceDiagram
    actor U as You
    participant A as Login command
    participant S as Swiggy
    A->>S: Register the app
    S-->>A: client_id
    A->>U: Open Swiggy's sign-in page
    U->>S: Sign in
    S-->>A: One-time authorization code
    A->>S: Code and PKCE verifier
    S-->>A: Access token
```

- Tokens are saved unencrypted in `.swiggy_mcp` in your home folder, outside the project. Keep that folder private.
- Tokens never go to the browser app, the model or the traces.
- The running app never opens a login by itself. It tells you which command to run.

Swiggy's reference: [Authentication](https://mcp.swiggy.com/builders/docs/start/authenticate.md) · [Tool reference](https://mcp.swiggy.com/builders/docs/reference/index.md)

## Adding another agent

1. Write a system prompt that covers one job.
2. List its tools in the tool policy and in `AGENT_TOOLS`. Anything unlisted stays blocked.
3. Describe the service in the orchestrator's prompt.
4. If it can spend money or make a commitment, send that step through the checkout workflow.
5. Add messages for it to `tests/evals/router_eval.py` and run the evaluation.

Next: [Built with LangGraph and LangChain](LANGGRAPH_AND_LANGCHAIN.md) · [Tracing, cost and tests](OBSERVABILITY.md) · [How it works](HOW_IT_WORKS.md)
