# DineFlow AI — Backend

FastAPI + LangGraph + ChromaDB + WebSocket backend for **DineFlow AI**, a real-time multi-agent restaurant ordering, menu inquiry, and waiter workflow platform.

---

## Features

- **Role-Based JWT Authentication:** Login for `customer`, `waiter`, and `admin` roles using `bcrypt` password hashing and HS256 JWT tokens (`PyJWT`).
- **LangGraph Multi-Agent Orchestrator (`ai/`):**
  - `prompt_guardrail_agent` (`gpt-4o`): Validates relevance, blocks prompt injection and unauthorized SQL/data access, and sanitizes input.
  - `role_router`: Routes validated requests to `customer_flow` or `waiter_flow` (`gpt-4.1`).
  - **Tools:** Read-only SQLite `SELECT` query agent, deterministic dish stock & reservation tool, waiter assignment tool, and role-filtered ChromaDB RAG (`jina-embeddings-v3`).
- **Deterministic Order & Stock Engine:** Prices, totals, stock availability, and stock deductions are computed directly from SQLite (`50` seeded dishes) rather than trusted to LLM output.
- **Real-Time WebSockets:** Pushes `CHAT_MESSAGE`, `WAITER_NOTIFICATION`, `ORDER_PLACED`, `ORDER_STATUS_UPDATED`, `ORDER_PAID`, and `ORDER_DELETED` events across sessions.
- **Per-IP Token Bucket Rate Limiter:** Configured via `RATE_LIMIT_CAPACITY` (default `10` burst) and `RATE_LIMIT_REFILL_SECONDS` (default `20`s per new token), returning `429 Too Many Requests` with `Retry-After`.

---

## Tech Stack

- **API & WebSockets:** FastAPI, Uvicorn, Pydantic v2
- **Database:** SQLite (`dineflow.db`)
- **AI & RAG:** LangGraph, LangChain, OpenAI (`gpt-4.1`, `gpt-4o`), ChromaDB, Jina Embeddings (`jina-embeddings-v3`)
- **Auth & Security:** `PyJWT`, `bcrypt`, `python-dotenv`, custom `TokenBucketRateLimiter`

---

## Folder Structure

```text
DineFlow_AI_Backend/
├── main.py                  # FastAPI app, lifespan, rate-limit middleware, CORS, routers
├── requirements.txt
├── .env.example
├── .gitignore
├── config/
│   └── env.py               # Centralized environment settings
├── utils/
│   ├── constants.py         # Enums (UserRole, OrderStatus), welcome text, fallback image
│   ├── security.py          # Password hashing, JWT encode/decode, verify_token deps
│   └── rate_limiter.py      # Per-IP TokenBucketRateLimiter + IP extraction
├── schemas/                 # Pydantic DTOs (auth, chat, order, agent)
├── routes/                  # Thin HTTP & WebSocket routers (auth, chat, order, notification, ws)
├── services/                # Business logic & WebSocket ConnectionManager
├── db/                      # SQLite schema init (database.py), seed data (seed.py), queries.py
├── ai/                      # prompts.py, tools.py, orchestrator.py, rag.py
└── documents/               # Role-scoped RAG knowledge base (customer/, waiter/)
```

---

## Quick Start

### 1. Create Virtual Environment & Install Dependencies
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your keys:
```bash
cp .env.example .env
```

Required / configurable variables:
- `OPENAI_API_KEY` — OpenAI key for LangGraph agents (`gpt-4.1` / `gpt-4o`)
- `JINA_API_KEY` — Jina API key for `jina-embeddings-v3`
- `JWT_SECRET_KEY` — Secret for signing JWTs
- `JWT_EXPIRE_HOURS` — Token expiration in hours (default `24`)
- `CORS_ORIGINS` — Comma-separated allowed origins (default `http://localhost:5173,http://127.0.0.1:5173`)
- `RATE_LIMIT_CAPACITY` — Initial burst per IP (default `10`)
- `RATE_LIMIT_REFILL_SECONDS` — Seconds per refilled token (default `20`)

### 3. (Optional) Index RAG Documents into ChromaDB
```bash
python -m ai.rag
```

### 4. Run the Server
```bash
python main.py
```
- Server: `http://127.0.0.1:8000`
- Interactive Swagger Docs: `http://127.0.0.1:8000/docs`

---

## Demo Accounts (Password: `123`)

| Role | Username | Name |
|---|---|---|
| Customer | `customer` | Sarah Customer |
| Waiter | `waiter_alex`, `waiter_maya`, `waiter_leo`, `waiter_elena`, `waiter_david` | Restaurant Staff |
| Admin | `admin` | Manager Admin |

---

## API Overview

| Group | Endpoints |
|---|---|
| **Auth** | `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/waiters` |
| **Chat** | `POST /api/chat/sessions`, `GET /api/chat/sessions`, `GET /api/chat/customer-sessions`, `GET /api/chat/sessions/{session_id}/messages`, `POST /api/chat/message` |
| **Orders** | `GET /api/chat/orders`, `POST /api/chat/orders/{order_id}/accept`, `POST /api/chat/orders/{order_id}/status`, `POST /api/chat/orders/session/{session_id}/accept`, `POST /api/chat/orders/{order_id}/pay`, `POST /api/chat/orders/pay-all`, `DELETE /api/chat/orders/{order_id}` |
| **Notifications** | `GET /api/chat/notifications`, `POST /api/chat/notifications/{notification_id}/read` |
| **WebSockets** | `WS /ws/{session_id}`, `WS /ws/orders/{session_id}` |
