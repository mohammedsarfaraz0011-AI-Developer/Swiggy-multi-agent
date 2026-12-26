# Built with LangGraph and LangChain

This page explains how each library is used.

| Library | Job in this project |
|---|---|
| **LangGraph** | Decides what runs next: routing, conversation state, streaming, and the pause for approval |
| **LangChain** | Runs each agent: prompts, tools, model calls and typed answers |
| **LangSmith** | Records what happened in each chat |

The backend is two files: `langgraph_orchestrator.py` holds both graphs, and `swiggy_sub_agents.py` holds the agents, tools and prompts.

## Two LangGraph graphs

There are two separate graphs, so a bill waiting for approval never blocks the chat.

### 1. The chat graph

```mermaid
flowchart TB
    S([START]) --> O[orchestrator]
    O -->|food| F[food_agent]
    O -->|instamart| I[instamart_agent]
    O -->|dineout| D[dineout_agent]
    O -->|address| A[address_agent]
    O -->|direct reply| E([END])
    F & I & D & A --> N{Task left?}
    N -->|no| E
    N -->|yes| X[Next agent]
```

The state is small: the messages, the service in use and the tasks still to do. It never holds a token, a trusted cart or an "approved" flag.

Every node uses the same rule to pick the next one: go to the first pending task, or stop. That is how "order milk and also book a table" works: the orchestrator returns two tasks, and the graph runs the Instamart agent, then the Dineout agent.

### 2. The checkout graph

```mermaid
flowchart LR
    S([START]) --> P[prepare_review] --> W[await_approval] --> R[revalidate]
    R -->|bill is the same| X[execute] --> E([END])
    R -->|anything changed| E
```

No node here uses a model. `await_approval` pauses the graph with `interrupt()`.

The Approve button resumes it with `Command(resume=True)`. The next node doesn't trust that value. It checks the approval in SQLite and reads the cart from Swiggy again before anything is sent.

### LangGraph features used

| Feature | Used for |
|---|---|
| `StateGraph` and conditional edges | Routing a message to one agent, or two in turn |
| `add_messages` | Building up the conversation |
| `InMemorySaver` with `thread_id` | Keeping each conversation separate |
| `interrupt()` and `Command(resume=...)` | Human approval before an order |
| `get_stream_writer()` with `stream_mode="custom"` | Live progress such as "Checking Food", sent to the browser as server-sent events |
| `recursion_limit` | Stopping an agent that loops, after 24 steps |

## The orchestrator

Routing is one model call with a typed answer, so there is no free text to parse. The answer holds either a list of up to two tasks, or a short reply when a question is better.

It sees the last 10 messages and the service in use, so "make it two" goes to the agent you were already talking to. If only one task comes back, the user's own words are passed on. That stops the router turning "I need milk" into "Order milk".

## Four LangChain agents, one factory

All four agents come from the same `create_agent` call. Only the prompt and the tools change. The answer format is a fixed schema, set with `ToolStrategy`.

| Agent | Finds things with | Changes things with |
|---|---|---|
| Food | `search_restaurants`, `search_menu`, `get_restaurant_menu`, `view_cart` | `add_to_cart`, `set_cart_quantity` |
| Instamart | `search_products`, `your_go_to_items`, `view_cart` | `add_to_cart`, `set_cart_quantity` |
| Dineout | `search_restaurants_dineout`, `get_available_slots` | |
| Address | `list_addresses` | `create_address`, `update_address`, `delete_address`, each confirmed by a button |

### Typed answers instead of trusted text

An agent returns an `AgentResult`: a short message, the keys of the items to show, and flags such as `checkout_requested`. It doesn't return prices. Code looks up each key in Swiggy's results and drops any key it doesn't recognise, so an invented dish or price can't reach a card.

### Tools wrapped before the model sees them

Swiggy's tools are discovered at runtime over MCP, then wrapped as LangChain `StructuredTool`s. The wrapper:

- keeps only the tools on that agent's list
- removes `addressId`, latitude and longitude from the tool's inputs where code should fill them in, so the model can't choose or leak an address
- turns results into short cards, with at most 30 sent to the model
- returns errors as plain text, so the agent can explain the problem

## MCP connection

`langchain.mcp.MCPAdapter` connects LangChain to Swiggy's MCP servers, with one client per service. Every tool is classed as read, cart, address or transaction. Anything else is blocked. `langchain.mcp` is still in beta.

## LangSmith tracing

Each chat runs under the name `food_stori` with its `thread_id`. The checkout graph always runs with tracing off, so bills and orders are never sent. See [Tracing, cost and tests](OBSERVABILITY.md).

Next: [Architecture](ARCHITECTURE.md) · [How it works](HOW_IT_WORKS.md) · [Setup](SETUP.md)
