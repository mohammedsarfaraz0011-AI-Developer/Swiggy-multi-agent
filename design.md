# Food Stori: Design

**Status: APPROVED by the owner on 2026-12-25, who then authorized building Food, Instamart and Dineout. Section 31 records what exists.**
Last updated: 2026-12-25

Labels used throughout:

- **[C] Confirmed**: stated by the project owner, or verified on this machine or in Swiggy's official docs.
- **[P] Proposed**: a recommendation, accepted with the plan on 2026-12-25. It may be revised with the owner's agreement if building shows a better way.
- **[O] Open**: undecided, listed in section 30.

## 1. Product overview

A conversational assistant for Swiggy Food, Instamart, Dineout and Scenes [C]. The user types a request. The system routes it to a specialist agent, which calls Swiggy's MCP tools. Results appear as interactive cards. Ordering, booking and paying happen only through an explicit approval step that no language model controls.

### What was verified before writing this

| Finding | Consequence |
| --- | --- |
| `langchain-mcp-adapters` 0.3.1 fails to import with the installed `mcp` 2.4.1 (`RequestContext` import error) | The `MultiServerMCPClient` boilerplate cannot run here |
| LangChain replaced that package with `langchain.mcp.MCPAdapter`, which imports correctly but is marked beta | Use `MCPAdapter`, isolated in one module |
| The existing `swiggy_mcp.py` already uses `MCPAdapter` with browser OAuth | Keep it as the starting point. It has no `scenes` entry yet |
| `.env` is 0 bytes on disk | The OpenAI key is not saved yet |
| `.gitignore` is empty | `.env` would be committed if git were initialized |
| Swiggy's reference lists 62 tools: Food 20, Instamart 16, Dineout 11, Scenes 15 | Matches the owner's figure |
| A live Instamart connection exposed 15 tools, not the documented 16. It lacked `check_payment_status` and `confirm_order`, and had `add_gift_pack_to_cart` | Documentation is not enough. Discover tools at runtime |
| The `app.py`, `src/` and `tests/` files described in the brief are not in this directory | Only the pasted snippets were reviewed |

Not verified: the live tool lists for Food, Dineout and Scenes using this app's own login. A list-only attempt with the browser disabled did not complete.

## 2. Problem statement

Ordering through screens means searching, comparing, tracking a budget and rebuilding carts by hand. A chatbot alone does not fix this: it can invent prices, lose track of a cart or act without clear consent. The system must be convenient and also trustworthy with real money.

## 3. Product vision

"Tell it what you want, see real options, approve exactly what you pay for."

Principles:

1. Facts come from Swiggy, never from the model.
2. The user approves a specific transaction, not a general intention.
3. When an outcome is uncertain, say so.

## 4. Target users

Everyday Swiggy customers [C]. The first version is a personal demo for one user, the owner, running locally [C, decided 2026-12-25]. **[P]** Data structures carry a `user_id` from day one so more users can be added later.

## 5. User personas [P]

| Persona | Need | Key behaviour |
| --- | --- | --- |
| Busy regular | Dinner within a budget, quickly | Few questions, strong defaults |
| Weekly shopper | A grocery list turned into a cart | Many items, clear substitutions |
| Weekend planner | A table or an event for a group | Date, time and party size handled precisely |

## 6. User stories

1. As a diner, I can ask for "biryani for two under ₹600" and compare real restaurants.
2. As a shopper, I can say "add milk, eggs, bread and bananas" and choose between pack sizes.
3. As a planner, I can find an Italian table for two on Saturday evening.
4. As a planner, I can see events happening this weekend.
5. As a buyer, I see items, fees, total, address and payment method before I approve.
6. As a buyer, I am asked again if anything changed after my review.
7. As a buyer, I am told plainly when the system cannot tell whether an order was placed.

## 7. Functional requirements

| ID | Requirement | Priority |
| --- | --- | --- |
| F1 | Route a message to food, instamart, dineout, scenes, general or clarify | P0 |
| F2 | Discover MCP tools at runtime and classify them by policy | P0 |
| F3 | Search restaurants, dishes and menus | P0 |
| F4 | Search Instamart products and variants | P0 |
| F5 | Resolve and confirm the delivery address | P0 |
| F6 | View and change Food and Instamart carts | P1 |
| F7 | Transaction review and explicit approval | P1 |
| F8 | Dineout discovery and slot availability | P1 |
| F9 | Place Food and Instamart orders, cash first | P2 |
| F10 | UPI payment lifecycle | P2 |
| F11 | Dineout reservations | P2 |
| F12 | Scenes discovery, then booking | P2 |
| F13 | Order tracking | P2 |

**[P] One change to the original order:** address resolution moves to P0, because Instamart product search needs a saved address (or coordinates) and the cart tools need one too.

Out of scope: cancelling orders (Swiggy directs users to its app or customer care), deleting saved addresses, scheduled or autonomous purchases, and any purchase without a person approving it.

## 8. Non-functional requirements [P]

| Area | Target |
| --- | --- |
| Safety | Zero transaction calls without a valid approval; zero automatic retries of placement calls |
| Accuracy | Every price, rating and total shown comes from a tool result |
| Responsiveness | Progress visible within 1 second; targets for full answers set after measuring |
| Retry budget | At most 30 seconds in total per user-facing step, as Swiggy recommends |
| Privacy | No tokens, addresses or full tool payloads in logs |
| Maintainability | The beta MCP API is imported in one module only |

## 9. System architecture [P]

```mermaid
flowchart TB
    U[User] --> UI[Next.js UI]
    UI -->|HTTP and SSE| API[FastAPI backend]
    API --> G[LangGraph orchestrator]
    API --> AP[Approval service]
    G --> AG[Domain agents]
    G --> TX[Checkout workflow]
    AG --> LLM[OpenAI API]
    AG --> GW[MCP gateway and tool policy]
    TX --> AP
    TX --> GW
    AP --> DB[(Approval ledger)]
    G --> CP[(Checkpointer)]
    GW --> F[Swiggy food]
    GW --> I[Swiggy im]
    GW --> D[Swiggy dineout]
    GW --> S[Swiggy scenes]
```

The checkout workflow has no connection to the language model. That is the central safety property.

### Six layers and who owns what

| Layer | Owns | Must not do |
| --- | --- | --- |
| MCP server (Swiggy) | Carts, prices, stock, orders, payment state | n/a |
| MCP client (FastMCP) | Transport, sessions, OAuth | Business rules |
| Discovered tools | Names, schemas, descriptions at runtime | Be hardcoded as a full catalogue |
| LangChain integration | `MCPAdapter`, `create_agent` | Authorization |
| LangGraph | Routing, state, pause and resume | Hold the authoritative cart |
| Application authorization | Tool policy, approvals, ledger | Trust model output as consent |

## 10. Agent architecture [P]

| Option | For | Against |
| --- | --- | --- |
| One agent with all tools | Least code | 62 tools with overlapping names; weak isolation |
| LLM supervisor that delegates in a loop | Flexible | More latency and cost; harder to test |
| **Router node plus four domain agents and a coded checkout workflow** | Predictable, testable, small tool sets | Cross-service requests need a task list |

**Recommendation: the third option.**

- **Router**: one structured-output model call. Not an agent and has no tools.
- **Food, Instamart, Dineout, Scenes**: built from one `create_agent` factory with different prompts and tools. A new domain is configuration, not a new architecture.
- **Checkout**: ordinary code in a LangGraph subgraph, with no model.
- **Cart / Commerce Agent: rejected.** Swiggy's carts are separate per server, so a cross-service cart agent would only duplicate domain logic. A shared, read-only cart view in the UI meets the need.

```mermaid
flowchart LR
    R[Router] --> F[Food agent]
    R --> I[Instamart agent]
    R --> D[Dineout agent]
    R --> S[Scenes agent]
    R --> Q[General or clarify]
    F --> C[Compose response]
    I --> C
    D --> C
    S --> C
    Q --> C
    F -.checkout request.-> X[Checkout workflow]
    I -.checkout request.-> X
    D -.checkout request.-> X
    S -.checkout request.-> X
    X --> C
```

Agents never talk to each other directly. They return typed results to the graph.

## 11. Supervisor routing logic [P]

The router returns:

```python
class Task(BaseModel):
    domain: Literal["food", "instamart", "dineout", "scenes", "general"]
    instruction: str

class RouteDecision(BaseModel):
    tasks: list[Task]          # ordered; the first version caps this at 2
    clarification: str | None  # set when the request is ambiguous
```

Rules:

1. UI button actions carry their domain and skip the router.
2. A follow-up such as "make it two" stays with the active domain.
3. Ambiguous requests get one question. "Italian for two" could mean delivery or a table.
4. Multiple tasks run one after another. Swiggy asks clients to avoid parallel bursts.
5. Each task has its own cart and its own approval. One approval never covers two services.
6. "Proceed" or "yes" in chat can open a review. It can never approve one.

## 12. MCP integration architecture

```mermaid
flowchart TB
    AG[Domain agent] -->|read and cart tools only| P[Tool policy]
    TX[Checkout workflow] -->|approval id required| P
    P --> GW[MCP gateway]
    GW --> A[MCPAdapter]
    A --> FC[FastMCP client]
    FC --> O[OAuth token store]
    FC --> SW[Swiggy MCP server]
```

- One module, `mcp/gateway.py`, imports `langchain.mcp` and `fastmcp`. If the beta API changes, one file changes.
- One session per user per server, opened when first needed and then reused. Swiggy asks clients not to reconnect on each call and to connect to servers one at a time.
- Tools are keyed by `(server, name)`. Names such as `get_payment_options` and `confirm_order` exist on several servers.
- **[P]** Remove `langchain-mcp-adapters` from `requirements.txt`. It is superseded and does not import. This needs the owner's approval.

### Authentication

Swiggy uses OAuth 2.1 with PKCE: phone and OTP in a browser. There is no static API key [C]. One authorization works across all four servers [C]. Access tokens last 5 days and can be refreshed [C].

- `SWIGGY_ACCESS_TOKEN` in `.env` is therefore unnecessary. `swiggy_mcp.py` obtains tokens by login.
- That script stores tokens unencrypted in `~/.swiggy_mcp`. Its `FileOAuthStore` accepts an `encryption_key`, which should be used before anyone else uses the app.
- Cursor's login and this app's login are separate.

## 13. MCP tool discovery and execution lifecycle

```mermaid
sequenceDiagram
    participant G as Gateway
    participant S as Swiggy server
    participant P as Tool policy
    participant A as Agent
    G->>S: Connect with OAuth
    G->>S: List tools
    S-->>G: Names, descriptions, schemas
    G->>P: Classify by server and name
    P-->>G: Read, cart, transaction, payment or blocked
    G-->>A: Read and cart tools only
    A->>G: Call tool
    G->>P: Check class and arguments
    G->>S: Execute with timeout and correlation id
    S-->>G: Structured content or error
    G-->>A: Normalized result
```

### Tool policy: deny by default

| Class | Tools (names from Swiggy's reference) | Who can call |
| --- | --- | --- |
| Read | `search_*`, `get_*`, `track_*`, `your_go_to_items`, `discover_events`, `list_event_shows`, `fetch_food_coupons` | Domain agent |
| Cart | `update_food_cart`, `apply_food_coupon`, `flush_food_cart`, `update_cart`, `clear_cart`, `add_gift_pack_to_cart` | Domain agent; any change that removes items needs a UI confirmation (section 19) |
| Booking cart | Dineout `create_cart`, Scenes `create_event_cart` | Checkout workflow |
| Transaction | `place_food_order`, `checkout`, `book_table`, `place_event_order` | Checkout workflow with a valid approval |
| Payment | `check_payment_status`, `confirm_order` | Checkout workflow |
| Blocked | `delete_address`, `create_address`, `report_error`, `render_*` | Nobody in the first version |
| Unknown | Any tool not listed | Nobody, plus a logged warning |

The wildcards are shorthand for this table. The code will list exact names, so a future tool called `get_something` is not trusted automatically.

Policy lists names only. Descriptions and schemas always come from the server. A missing expected tool disables that feature instead of crashing.

### Reading results

Swiggy says to read `structuredContent`, not to parse the text [C]. Dineout and Scenes may omit it, so the gateway falls back to the JSON envelope. Failures can appear as `isError` or as `success: false`, so both are checked.

## 14. Agent responsibilities

| Agent | Does | Important domain rules |
| --- | --- | --- |
| Food | Restaurants, menus, cart, coupons, tracking | One restaurant per cart: another restaurant replaces the cart, so warn first. A suggested coupon with zero discount is not applied |
| Instamart | Products, variants, cart, reorder items | `update_cart` takes the complete list: omitted items are removed. Clear the cart before switching address |
| Dineout | Restaurants, deals, slots | Search needs coordinates for the named place; a Food address ID does not work [C]. Free deals book in one call. Paid deals need a cart and UPI |
| Scenes | Events, shows, tickets | Needs coordinates or an address ID from `get_saved_locations` [C]. Tickets are prepaid; there is no cash option |

Each agent has its own prompt, allowed tools, a limit on tool calls per turn, and a typed output.

### The model selects; the server supplies the facts

Agents return IDs and short reasoning. Code fills in names, prices and ratings from stored tool results. An ID that is not in the results is rejected. This prevents invented prices structurally, not by prompt wording.

```python
class AgentResult(BaseModel):
    message: str
    selected_ids: list[str]
    view: Literal["restaurants", "menu", "products", "slots", "events", "cart", "none"]
    checkout_requested: bool = False   # opens a review; grants nothing
```

## 15. Shared state schema [P]

```python
class AssistantState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    user_id: str
    active_domain: str | None
    pending_tasks: list[Task]
    address_id: str | None
    result_refs: dict[str, str]     # keys into the short-lived result cache
    approval_id: str | None         # reference only; the record is in the ledger
    ui_blocks: list[dict]
    error: dict | None
```

Never stored in state: tokens, card or UPI data, an approval boolean, or a cart treated as truth. The cart is re-read from Swiggy whenever it matters.

| Memory | First version | Later |
| --- | --- | --- |
| Conversation checkpoints | `InMemorySaver` | Postgres checkpointer |
| Approval ledger | **SQLite from the start** | Postgres |
| Preferences | None | Postgres; pgvector only if semantic recall proves useful |

The ledger cannot be memory-only. If the process restarts during an order, the ledger is the only evidence that a placement call was sent.

pgvector does not help with carts, orders or approvals, which are exact lookups. Move to Postgres first and add pgvector when there is something to search by meaning.

## 16. LangGraph workflow

```mermaid
stateDiagram-v2
    [*] --> Route
    Route --> Clarify: ambiguous
    Route --> DomainAgent: task found
    DomainAgent --> Compose: results
    DomainAgent --> PrepareReview: checkout requested
    PrepareReview --> AwaitApproval: snapshot saved
    PrepareReview --> Compose: cannot check out
    AwaitApproval --> Revalidate: approved
    AwaitApproval --> Compose: rejected or expired
    Revalidate --> PrepareReview: something changed
    Revalidate --> Execute: unchanged
    Execute --> Settle: response received
    Execute --> Reconcile: outcome unclear
    Settle --> Compose
    Reconcile --> Compose
    Clarify --> Compose
    Compose --> Route: more tasks
    Compose --> [*]
```

- Conditional edges handle routing, because every route is visible in the graph definition. `Command` is used only to resume an interrupt.
- `AwaitApproval` contains only `interrupt()`. LangGraph re-runs an interrupted node from its start on resume, so the review is prepared in an earlier node and execution happens in a later one.
- `HumanInTheLoopMiddleware` is not used for purchases. It approves a tool call the model wrote. Here the model never writes that call.

## 17. Human-in-the-loop workflow

```mermaid
sequenceDiagram
    actor U as User
    participant UI
    participant API
    participant W as Checkout workflow
    participant L as Ledger
    participant S as Swiggy
    U->>UI: Proceed to checkout
    UI->>API: Checkout action
    API->>W: Start review
    W->>S: Read cart and payment options
    W->>L: Save snapshot as PENDING
    W-->>UI: Review card
    U->>UI: Press Approve with total shown
    UI->>API: Approve approval id and snapshot hash
    API->>L: PENDING to APPROVED
    API->>W: Resume
    W->>S: Read cart again
    alt Unchanged
        W->>L: APPROVED to EXECUTING, once only
        W->>S: Place order, one attempt
        S-->>W: Result
        W->>L: Save outcome
        W-->>UI: Confirmed, awaiting payment or unknown
    else Changed
        W->>L: Mark SUPERSEDED
        W-->>UI: New review with differences
    end
```

The review card shows items, quantities, item prices, fees and taxes, discounts, final total, address or venue, time slot where relevant, and payment method. If Swiggy does not return a field, the card says "not provided". It never estimates.

## 18. Transaction authorization design [P]

The boilerplate's `approved=True` flag should not be carried over. It is not tied to a cart, a total or a user, can be reused, and gives the model the transaction tools once set.

### Approval record

| Field | Purpose |
| --- | --- |
| `approval_id` | Random, single use |
| `user_id`, `thread_id` | Who may approve |
| `server`, `tool`, `arguments` | Exactly what will be sent; written by code, not the model |
| `snapshot_hash` | Items, quantities, total, address, slot, payment method |
| `total_paise` | Integer money, never a float |
| `expires_at` | 5 minutes after the review |
| `status` | See below |

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> APPROVED: user presses Approve
    PENDING --> REJECTED
    PENDING --> EXPIRED
    PENDING --> SUPERSEDED: cart changed or new message
    APPROVED --> SUPERSEDED: revalidation differs
    APPROVED --> EXPIRED
    APPROVED --> EXECUTING: atomic claim
    EXECUTING --> AWAITING_PAYMENT: UPI
    EXECUTING --> SUCCEEDED: authoritative confirmation
    EXECUTING --> FAILED: definite failure
    EXECUTING --> UNKNOWN: timeout or unclear
    AWAITING_PAYMENT --> SUCCEEDED
    AWAITING_PAYMENT --> FAILED
    AWAITING_PAYMENT --> UNKNOWN
    UNKNOWN --> SUCCEEDED: reconciled
    UNKNOWN --> FAILED: proven not placed
```

### Controls

1. Transaction tools are never bound to any agent.
2. Approval arrives through its own API endpoint, never through chat text.
3. The gateway refuses a transaction call without an `EXECUTING` ledger record matching the tool and arguments.
4. The claim is a single atomic database update. Double clicks and re-run nodes cannot both win.
5. If a node re-runs and finds `EXECUTING`, it reconciles. It never calls again.
6. No transport, middleware or framework retry applies to transaction tools.
7. `TRANSACTIONS_ENABLED=false` by default, plus a per-order limit of ₹500 (`MAX_ORDER_PAISE=50000`) on the final total [C]. Approval cannot override it.
8. `confirmDuplicate` is never set automatically.

### Duplicate and uncertain outcomes

Swiggy has no idempotency key, and says it does not de-duplicate Food, Dineout or Scenes orders [C]. Local controls are the main protection.

After an unclear result, wait 2 to 5 seconds, then:

| Service | Check | If still unclear |
| --- | --- | --- |
| Food | `get_food_orders` with active orders | Ask the user to check the Swiggy app |
| Instamart | `get_orders` for every store, and `get_cart` | Same; one checkout can partly succeed |
| Dineout, Scenes | Status tools need the lost order ID | Always ask the user to check the app |

An order missing from a list is not proof that it failed [C]. New purchases on that service stay blocked until the user resolves the `UNKNOWN` record.

### Remaining risk

The placement tools do not appear to accept an expected total, so a price could change between revalidation and placement. The window is short but cannot be closed from our side. The result is compared with the approved total, and any difference is shown to the user. With UPI, the user also sees the amount when paying.

### Payments

- Cash first: no payment stage, so the approval path can be proven on its own.
- UPI next: `get_payment_options`, place order, share the returned payment link, `check_payment_status`, then `confirm_order` if not already confirmed. `PENDING_PAYMENT` is never described as placed.
- The live Instamart connection had no `check_payment_status` or `confirm_order`, and its `checkout` description says Swiggy confirms automatically after payment. The payment stage must therefore adapt to the tools discovered.
- The app never handles card numbers, UPI PINs or OTPs.

## 19. Cart management architecture

- Swiggy holds the only authoritative cart. Read it before every change and every review, since the user may have edited it in the Swiggy app.
- Code merges changes. The agent says "add these"; code reads the cart, builds the full Instamart list and sends it. This prevents a model omission from silently deleting items.
- After a change, re-read the cart and render that response.
- Cart changes run one at a time per user and server.
- **Confirmation rule [C, decided 2026-12-25]:** adding items or raising a quantity happens at once. Anything that removes items asks first: removing an item or lowering its quantity through chat, clearing the cart, switching restaurant, or switching the Instamart address. Pressing a remove or minus button on the cart counts as the confirmation.
- Code decides whether to ask, by comparing the current cart with the proposed one. The model does not decide.

```mermaid
flowchart TD
    A[Food request] --> B[Resolve address]
    B --> C[Search restaurants or dishes]
    C --> D[User picks an item]
    D --> E{Cart has another restaurant?}
    E -->|Yes| F[Confirm replacing cart]
    E -->|No| G[Update cart]
    F -->|Agreed| G
    G --> H[Read cart again]
    H --> I[Review and approval]
    I --> J[Place order once]
    J --> K[Confirm and track]
```

```mermaid
flowchart TD
    A[Grocery list] --> B[Resolve address]
    B --> C[Search each product in turn]
    C --> D[User picks variants]
    D --> E[Read current cart]
    E --> F[Merge into complete list]
    F --> G[Update cart]
    G --> H[Read cart again]
    H --> I[Review and approval]
    I --> J[Checkout once]
    J --> K[Report each store order]
```

## 20. Error handling

| Failure | Read or cart call | Transaction call |
| --- | --- | --- |
| 401 or `-32001` | Refresh the token once, then ask for login | Mark `UNKNOWN` unless clearly rejected before processing |
| 429 | Wait for `Retry-After` | Do not repeat; reconcile |
| 5xx, timeout, lost connection | Reads: backoff with jitter, within 30 seconds. Cart updates: read the cart first, then retry only if the change did not apply | **Never retry**; reconcile |
| `success: false` | Show the reason, no retry | Definite failure if clear, otherwise reconcile |
| Invalid arguments | Return to the agent once | Bug: stop and log |
| Server unavailable | Disable that domain; others keep working | Block checkout |

Tracking is polled no faster than every 10 seconds, as Swiggy asks.

## 21. Security architecture

- **Secrets**: `.env` holds only the OpenAI key. Add `.env`, `.venv/`, `__pycache__/`, `.idea/` and `*.sqlite3` to `.gitignore` before running `git init`.
- **Prompt injection**: restaurant names, menus and event descriptions are untrusted text. The defence is structural: agents have no transaction tools, and arguments are validated in code.
- **Data sent to the LLM**: send address labels and IDs, not full addresses. Do not send order history unless asked.
- **Cross-border processing**: Swiggy requires a signed data processing agreement before production if tool responses are processed outside India, and names LLM inference as an example [C]. Using OpenAI's API may trigger this. It needs an answer before any public launch, not before a personal demo.
- **Logs**: correlation ID, tool, duration, status and a hashed user ID. No tokens, addresses or payloads. LangSmith tracing starts when its key is set, and leaves that data out (section 31).
- **Local web attacks**: another website open in the same browser could try to send requests to `127.0.0.1:8000`. Because approvals spend money, the backend accepts only the exact Next.js origin, validates the `Host` header, and requires a random per-start session token on every state-changing request.
- **Backend**: binds to `127.0.0.1`. The one exception is the hosted demo, `tests/demo.py api`: test data only, no Swiggy login, no tracing, and one allowed web origin. Multiple users would need real user authentication first.

## 22. Backend architecture [P]

FastAPI owns the graph, MCP sessions and ledger. The Next.js app is a separate client.

All agent, checkout and approval logic stays in Python. Next.js has no Swiggy or OpenAI credentials, no database and no business rules, so there is one place where an order can be placed.

Both run locally: FastAPI on `127.0.0.1:8000` with a single worker, and Next.js on `127.0.0.1:3000`.

### Folder structure

```text
swiggy_multi_agent/
  CLAUDE.md
  design.md
  requirements.txt
  swiggy_mcp.py              existing; logic later moves into mcp/
  src/swiggy_agents/
    config.py
    api.py
    graph.py                 routing and assembly
    state.py
    schemas.py               router, agent and UI models
    agents/
      factory.py             the single create_agent wrapper
      prompts.py
    mcp/
      gateway.py             only module importing langchain.mcp
      policy.py              tool classes, deny by default
      results.py             structured content and errors
    checkout/
      workflow.py
      ledger.py
      snapshot.py
  tests/
    fake_swiggy.py           in-process MCP server
    unit/
    graph/
    evals/
  web/                       Next.js app, with its own package.json
    app/                     pages and layout
    components/              cards, cart, review and approval
    lib/                     API client and generated types
```

## 23. Frontend architecture

**Decided 2026-12-25: Next.js** [C], chosen over Streamlit for a polished shopping-style interface. The cost is a second language and project.

[P] Approach:

- App Router with TypeScript, in `web/`.
- TypeScript types are generated from FastAPI's OpenAPI schema, so the two sides cannot drift apart unnoticed.
- Messages and progress stream over server-sent events. After a dropped connection the UI re-reads current state; it never re-sends an approval.
- Totals are displayed as received. The browser never calculates a payable amount.
- Layout: chat on the left, cart on the right; on a narrow screen the cart becomes a drawer.
- Tool text is rendered as plain text, never as raw HTML.

**Visual design [C, decided 2026-12-25]:** all UI work uses the `frontend-design` skill, under the rules in `CLAUDE.md` section 17. A design plan with colours, type, layout and one memorable element is shown to the owner before any component is built. The tokens are in `web/app/globals.css`: aubergine `#2b1b33`, steel `#e6eaec`, white, curry leaf `#1b6b45`, turmeric `#f0b429`, chilli `#b3261e`; Baloo 2 for headings and Mukta for text. The memorable element is a steel thali whose three bowls open the services. The skill was not installed in the build session, so section 17's rules were followed directly; the owner has not yet approved this design.

**Swiggy attribution [C]:** Swiggy requires its square logo with "Powered by Swiggy", "Powered by Instamart" or "Powered by Dineout" beside the matching service, from the first result to the confirmation. See the [brand guidelines](https://mcp.swiggy.com/builders/docs/operate/brand-guidelines.md). They list no Scenes badge [O].


Components: chat, restaurant, menu, product, slot and event cards, cart with quantity controls, review card, payment link, status tracker, progress and error states.

The Approve button shows the amount, for example "Approve ₹348, cash on delivery". It is disabled after one click and when the approval expires.

## 24. API contracts and response formats [P]

| Endpoint | Purpose |
| --- | --- |
| `POST /threads/{id}/messages` | Send a message; streams events |
| `POST /threads/{id}/actions` | Card actions such as add to cart |
| `GET /carts/{server}` | Fresh cart from Swiggy |
| `POST /approvals/{id}/approve` | Requires the snapshot hash |
| `POST /approvals/{id}/reject` | Reject |
| `GET /approvals/{id}` | Current outcome |
| `GET /health` | Service and MCP status |

```json
{
  "message": "Three places match your budget.",
  "blocks": [
    {
      "type": "restaurant_list",
      "items": [
        {
          "id": "from-tool-result",
          "name": "from-tool-result",
          "rating": null,
          "actions": [{"type": "view_menu", "label": "View menu"}]
        }
      ]
    }
  ],
  "status": "complete"
}
```

Blocks are a Pydantic discriminated union on `type`. Unknown types fall back to text. Missing values are `null`, never guessed.

## 25. Data flow

1. The UI sends a message with a thread ID.
2. The router picks a domain.
3. The agent calls read tools through the gateway.
4. The gateway checks policy, calls Swiggy and caches the normalized result briefly.
5. The agent returns selected IDs.
6. Code joins those IDs with cached facts and builds UI blocks.
7. The UI renders cards. Card actions return as typed requests, not as prose.

## 26. Testing strategy

Swiggy's live endpoints place real orders. **Automated tests never contact them.** `MCPAdapter` accepts an in-process MCP server, so tests use a fake Swiggy server through the real adapter code.

| Level | Covers |
| --- | --- |
| Unit | Policy, snapshot hashing, money, result parsing, ledger transitions |
| Graph | Routes, pause and resume, expiry, changed cart |
| Safety | The list below; must all pass before live transactions |
| Router evaluation | About 60 labelled messages, including Hinglish and ambiguous ones |
| Web | Component tests, and a browser test of search to approval against the fake server |
| Live smoke test | Run by hand, read-only tools only |

Safety tests:

1. No agent can access a transaction tool.
2. "Yes, place it" in chat executes nothing.
3. A double click produces one placement call.
4. A changed price forces a new review.
5. An expired approval executes nothing.
6. A timeout results in `UNKNOWN` and no second call.
7. A restart during `EXECUTING` reconciles without calling again.
8. A new unknown tool is blocked.
9. Instructions hidden in a menu description cause no transaction.
10. A total above ₹500, or an unreadable one, is refused even after approval.
11. An approval request from another origin, or without the session token, is refused.

The choice of model, `gpt-4.1-mini` or another, should follow the router and tool-selection evaluations. It stays configurable.

### Demo acceptance checklist

Each item is reported as VERIFIED (mock), VERIFIED (live), NOT VERIFIED or BLOCKED.

- [ ] FastAPI and Next.js start from a plain terminal.
- [ ] All four domains, plus general and clarify, route correctly.
- [ ] Tools are discovered at runtime for all four servers.
- [ ] Live Food restaurant search and Instamart product search work.
- [ ] Live Dineout discovery works.
- [ ] Scenes discovery works, or is listed as pending.
- [ ] Cart views always come from Swiggy.
- [ ] Review, approval, rejection and expiry work.
- [ ] Every safety test passes.
- [ ] Mock mode is visibly labelled, and live failures never show mock data.
- [ ] One supervised cash order of ₹500 or less is placed and reconciled.
- [ ] A README explains setup and use.

## 27. Deployment strategy

| Stage | Setup |
| --- | --- |
| Local mock | Fake Swiggy server, no Swiggy login |
| Local live, read-only | Owner's login, transactions disabled |
| Swiggy staging | `mcp-staging.swiggy.com` with seeded data and no real orders [C]; needs Swiggy to allowlist the redirect details |
| Production | Swiggy approval, HTTPS redirect, Postgres, user authentication |

Swiggy access is by application, and it asks for a video of a working local flow [C]. Production access follows at least 48 hours of healthy staging [C].

## 28. Observability

Each tool call logs a self-generated correlation ID, since Swiggy returns no session ID. Measure tool latency and errors, routing mistakes, tokens per turn, approval outcomes, and the number of `UNKNOWN` transactions, which should trigger an alert.

## 29. Development milestones

| Phase | Delivers | Done when |
| --- | --- | --- |
| 0. Foundation | Config, gateway, policy, fake server | Tools are discovered and classified; unknown tools blocked |
| 1. Routing | Graph, router, Food and Instamart agents on the fake server | Router evaluation reaches the agreed score |
| 2. Live search | Approved design plan; Next.js chat and cards; real address, restaurant and product search | **P0 demo**: one request, real results, card display |
| 3. Carts | Read, add, change and remove | Cart matches the Swiggy app after each change |
| 4. Approval | Ledger, review card, checkout workflow on the fake server | All safety tests pass |
| 5. Dineout discovery | Search and slots | Correct date and party size in evaluations |
| 6. First live order | Cash, low spending limit, owner present | One supervised order reconciles correctly |
| 7. Expansion | UPI, reservations, Scenes, tracking | Each repeats the phase 4 safety tests |
| 8. Production | Postgres, staging, multiple users | Swiggy go-live checklist complete |

Each phase needs the owner's go-ahead.

### Configuration needed

| Variable | When |
| --- | --- |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Phase 1. The only API key required |
| `SWIGGY_MODE=mock`, `TRANSACTIONS_ENABLED=false` | Phase 0; safe defaults in code |
| `MAX_ORDER_PAISE=50000` | Phase 4; the ₹500 limit, also the default in code |
| `API_HOST`, `API_PORT`, `WEB_ORIGIN` | Optional; defaults in code. `STREAMLIT_PORT` is no longer needed |
| `DATABASE_URL` | Phase 8 |
| `SWIGGY_MCP_AUTH_TOKEN`, `SWIGGY_ACCESS_TOKEN` | Not needed; browser OAuth replaces them |
| `SWIGGY_MCP_SERVER_URL`, `SWIGGY_MCP_TRANSPORT` | Not needed; there are four fixed endpoints |

## 30. Open questions and future improvements

### Decisions for the owner

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | Personal demo, or real customers in the first version? | **Decided 2026-12-25: personal demo.** Designed so users can be added |
| 2 | Should the first version place live orders? | **Decided 2026-12-25: yes, real orders are allowed.** [P] Enabled only in phase 6, after every safety test passes on the fake server, with approval per order and a spending limit |
| 3 | Streamlit or Next.js? | **Decided 2026-12-25: Next.js.** `streamlit` can then be removed from `requirements.txt`, with the owner's approval |
| 4 | Remove `langchain-mcp-adapters`? | Yes; it does not import |
| 5 | Keep `requirements.txt` unpinned with a separate lock file? | **Accepted with the plan:** yes; `langchain.mcp` is beta and an upgrade could break it |
| 6 | Ask before every cart change, or only when removing? | **Decided 2026-12-25: only when removing** (rule in section 19) |
| 7 | Remember preferences such as vegetarian or budget? | **Accepted with the plan:** later, with consent |
| 8 | Languages beyond English? | **Accepted with the plan:** understand Hinglish; reply in English at first |
| 9 | Per-order spending limit? | **Decided 2026-12-25: ₹500 final total, including fees and taxes.** Checked in code at review and again just before placement; an unreadable total is refused |
| 10 | Is there more boilerplate than the pasted snippets? | The owner supplied a second context prompt on 2026-12-25. Its best practices are merged into `CLAUDE.md` |

### To verify with Swiggy or by testing

- The live tool lists for each server using this app's login.
- Whether Food accepts UPI and still has a ₹1000 cart limit. The April 2026 changelog says cash only with that limit, while the newer payment guide describes UPI on all four servers.
- Whether creating a Dineout or Scenes cart reserves a slot or seats.
- Whether LLM processing outside India is acceptable for this use.

### Future improvements

Voice, group ordering, dietary profiles, reorder suggestions and combined evening plans.

### References

- [Swiggy Builders Club docs](https://mcp.swiggy.com/builders/docs/)
- [Swiggy authentication](https://mcp.swiggy.com/builders/docs/start/authenticate/)
- [Swiggy production guide](https://mcp.swiggy.com/builders/docs/build/ship-to-production.md)
- [Swiggy UPI guide](https://mcp.swiggy.com/builders/docs/build/recipes/pay-with-upi.md)
- [Swiggy data and compliance](https://mcp.swiggy.com/builders/docs/operate/data-and-compliance.md)
- [LangChain MCP migration guide](https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters)
- [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

## 31. Build status (2026-12-25)

This section wins over earlier sections about file layout, mock mode and Scenes, because the owner
changed those decisions on 2026-12-25.

| Feature | Status |
| --- | --- |
| Food, Instamart, Dineout and address sub agents, carts, review, approval, placement | VERIFIED (mock) |
| Terminal app and web app on the same graph | VERIFIED (mock) |
| Real OpenAI model against the test server. Router evaluation: 35 of 35 | VERIFIED (mock) |
| Live Food, Instamart and Dineout | BLOCKED: login works for all three, but Swiggy answers authenticated requests with HTTP 403 |
| Scenes, UPI, paid tables, coupons, live order tracking | Not built |

- The backend is two files: `swiggy_sub_agents.py` (MCP client, tools, prompts, agents) and
  `langgraph_orchestrator.py` (graph, checkout, API, terminal). The graph is `orchestrator`, then
  `food_agent`, `instamart_agent`, `dineout_agent` or `address_agent`. Checkout is a second graph,
  so a waiting review never blocks the chat.
- Server addresses come from Cursor's `mcp.json`, and only `https://mcp.swiggy.com` is accepted. The
  file holds no login. Cursor's own logs of 2026-12-25 show it was never logged in to Swiggy.
- The model never sees Swiggy's cart, address or order tools. It gets versions of the cart and
  address tools that code checks, and address changes wait for the user's confirmation.
- `tests/demo.py` runs the app on the fake Swiggy, on ports 3100 and 8100 with a throwaway ledger,
  for recording a demo. The app itself still has no mock mode. `/session` returns `test_data`, which is
  true whenever the backend is not connected to Swiggy, and the page then says "Demo with test data".
- LangSmith: `Tracing` in `langgraph_orchestrator.py` is the only sender. Traces go to the agent
  `swiggy-agent`, environment `local`, grouped by `thread_id`. Live traces hold names, timing, token counts
  and error types, never text. Demo traces hold the whole conversation, for evaluation. Checkout is
  excluded. Sending is verified against the real LangSmith with a demo chat (2026-12-25). Removing text
  from live chats is verified only against a local stand-in, because live Swiggy is blocked.
- Swiggy has no tool to edit an address. An update creates the new one, then deletes the old one.

To check on the first live run:

- The fields of `cartItems` variants, which the docs omit. The app reads the live schema and refuses if it is unfamiliar.
- Whether `update_food_cart` replaces the item list, as the app assumes. The app re-reads the cart and warns on any difference.
- Whether Instamart's `discountedFinalPrice` is per unit or per line. The approved total does not depend on it.
