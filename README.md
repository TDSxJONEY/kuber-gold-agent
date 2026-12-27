# Kuber Gold Agent

A Python backend for **simulated** digital gold purchases and recurring gold SIPs. It implements Task 2 of the written Simplify Money assignment. It was designed from the written requirements; the original Kuber.AI product journey was not inspected. Tasks 0 and 1 are outside this repository.

## Quick start

With Docker Desktop running:

```text
docker compose up --build
```

Open [Swagger UI](http://localhost:8000/docs). The API works without a Gemini key. Docker uses a persistent named volume for SQLite and one application worker.

### Native Windows setup

Use Python 3.11 or later in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The default database is `data/kuber.db`. Startup creates its parent directory and tables. `/health`, `/ready`, and `/docs` provide basic checks.

## Configuration

Copy `.env.example` to `.env` if overriding defaults. `.env` is ignored by Git. `REFERENCE_PRICE=7500.00` is a **simulated reference price**, never a live quote. `MIN_PURCHASE=10.00` and `MAX_PURCHASE=100000.00` are assignment assumptions. `DATABASE_URL` sets the SQLite path. `SCHEDULER_ENABLED=false` disables the background worker for a separate test process.

For Gemini, set `GEMINI_API_KEY`, choose an available `GEMINI_MODEL`, and set `LLM_ENABLED=true`. Model availability depends on the account; the default identifier is only an example. Calls use the official `google-genai` SDK and a five second timeout. Gemini was not live verified in this project. Without a key, fixed educational replies and deterministic routing provide an explicitly logged offline fallback.

## Architecture

```mermaid
flowchart LR
    Client --> FastAPI
    FastAPI --> Conversation[Conversation router]
    Conversation --> Gemini[Gemini adapter]
    Conversation --> Purchase[Purchase service]
    FastAPI --> Purchase
    FastAPI --> SIP[SIP service]
    Worker[APScheduler worker] --> SIP
    SIP --> Price[Fixed price provider]
    Purchase --> Price
    SIP --> SQLite
    Purchase --> SQLite
    Conversation --> SQLite
    Conversation --> Logs[JSON audit logs]
    Purchase --> Logs
    SIP --> Logs
```

Business services accept a database session and clock. The worker invokes the same due execution service used by tests and `scripts/verify.py`. SQLite constraints and `BEGIN IMMEDIATE` serialize writes for this single instance deployment.

## Conversation and purchase flow

`POST /api/v1/chat` classifies obvious commands deterministically. Educational questions can use validated Gemini structured output; financial effects never come from model output. A purchase command creates a five minute quote. A separate confirmation executes it. Informational questions and quotes create no ledger entry. The direct purchase endpoint represents explicit authorization for automated clients and requires an idempotency key.

```mermaid
sequenceDiagram
    participant User
    participant API
    participant DB
    participant Price
    User->>API: Buy gold worth 333.33 (chat)
    API->>Price: Get simulated reference price
    API->>DB: Persist pending quote
    API-->>User: Quote and confirmation request
    User->>API: Confirm (new request ID)
    API->>DB: Lock, verify quote ownership and expiry
    API->>Price: Recheck price
    API->>DB: Insert transaction and mark quote confirmed
    API-->>User: Persisted receipt
```

A changed reference price requires a new quote. An expired or foreign quote cannot execute. Repeating a quote request with the same request ID returns the same quote; repeating a confirmation with the same request ID retrieves the previous receipt. The caller supplies `X-User-ID` on all user routes; it is a **demo identity**, not authentication. Users cannot read records under a different header identity through the API, but deployment requires real authentication before handling real accounts.

## SIP lifecycle

Daily, weekly, and monthly plans have durable next occurrence dates. Monthly plans retain their original anchor day: a plan anchored to the 31st runs on February 28/29, then March 31. The business calendar uses Asia/Kolkata; audit timestamps are UTC. Past start dates are rejected. A worker checks due occurrences each minute and processes at most 20 per run. This bounded catch up handles missed runs without unlimited work. Paused dates are skipped on resumption; cancellation is terminal.

```mermaid
stateDiagram-v2
    [*] --> active: create
    active --> paused: pause
    paused --> active: resume
    active --> cancelled: cancel
    paused --> cancelled: cancel
    cancelled --> [*]
```

```mermaid
flowchart TD
    Start[Worker or test clock] --> Lock[BEGIN IMMEDIATE]
    Lock --> Due[Find due active SIP]
    Due --> Occurrence[Create or retry durable occurrence]
    Occurrence --> Price[Request simulated price]
    Price -->|available| Commit[Insert transaction, complete occurrence, advance schedule in one commit]
    Price -->|unavailable| Failed[Mark occurrence failed; retain next date for retry]
    Commit --> Ledger[Ledger receipt]
```

The unique `(sip_id, scheduled_for)` occurrence and transaction indexes prevent duplicate instalments. Pricing outages retain a failed occurrence, do not create a success entry, and are retried on the next worker run. The schedule advances with the successful transaction in one database transaction. Multi process scheduling has not been validated; use one worker with SQLite.

## Financial precision and settlement

Rupee amounts are accepted as decimal **strings** and stored in integer paise. Prices support two decimals. Gold is integer units of 0.0001 g. Quantity rounds **down** to four decimals. For INR 333.33 at INR 7,500.00/g, the receipt credits `0.0444` g. That gold has reference value INR 333.00, leaving `rounding_residual_inr: "0.330000"`. The simulation records the full INR 333.33 as the charged amount and discloses the unallocated residual in each receipt and ledger entry. No refund or stored balance is simulated. This policy is identical for one time and SIP transactions. Inputs outside configured bounds, non finite values, excess precision, and oversized numbers are rejected.

## Idempotency and failures

Keys are scoped by user and operation. Identical retries return the persisted result; reusing a key with different input returns HTTP 409. A second intentional purchase uses a new key. SQLite unique constraints remain authoritative even after a restart. A price failure returns HTTP 503 for direct purchases; SIP failures remain retryable. No unknown or stale price is used. There is no external payment gateway.

## API reference

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health`, `/ready` | Process and database checks |
| POST | `/api/v1/chat` | Conversation, quote, confirmation, SIP language |
| POST | `/api/v1/purchases` | Explicit simulated purchase |
| GET | `/api/v1/purchases/{transaction_id}` | Owned receipt |
| GET | `/api/v1/users/{user_id}/ledger` | Owned ledger |
| POST | `/api/v1/sips` | Create plan |
| GET | `/api/v1/users/{user_id}/sips` | List plans |
| GET | `/api/v1/sips/{sip_id}` | Owned plan detail |
| POST | `/api/v1/sips/{sip_id}/pause` | Pause |
| POST | `/api/v1/sips/{sip_id}/resume` | Resume |
| POST | `/api/v1/sips/{sip_id}/cancel` | Cancel |

All user routes require `X-User-ID` (letters, digits, underscore, hyphen). An example PowerShell request:

```powershell
$h = @{ 'X-User-ID' = 'demo-user' }
Invoke-RestMethod http://localhost:8000/api/v1/chat -Method Post -Headers $h -ContentType 'application/json' -Body '{"message":"Buy gold worth 333.33 rupees","request_id":"quote-1"}'
Invoke-RestMethod http://localhost:8000/api/v1/chat -Method Post -Headers $h -ContentType 'application/json' -Body '{"message":"Confirm","request_id":"confirm-1"}'
Invoke-RestMethod http://localhost:8000/api/v1/users/demo-user/ledger -Headers $h
```

Direct purchase: `{"amount_inr":"500.00","idempotency_key":"payment-request-1"}` to `/api/v1/purchases`. SIP creation: `{"amount_inr":"500.00","frequency":"monthly","start_date":"2028-01-31","idempotency_key":"sip-1"}` to `/api/v1/sips`. Both use the same header. An optional `anchor_day` sets a monthly day when the start date is clipped.

## Verification and development

Run the isolated, repeatable demonstration and checks:

```powershell
python scripts/verify.py
python scripts/live_smoke.py
ruff format --check .
ruff check .
python -m pytest -q
```

The verification script uses in process HTTP calls and an isolated temporary SQLite database. It runs a real service execution path with a controlled clock; it does not contact Gemini or a payment provider. It prints correlated JSON audit events for `walkthrough`. For a saved log file, run `python scripts/filter_logs.py path/to/app.log demo-user`. Console logs are JSON lines and do not include API keys. See [the recording guide](docs/walkthrough.md).

## Security and limitations

User messages and LLM output are untrusted. Deterministic services enforce amounts, quote ownership, price and confirmation. Pydantic rejects unexpected request fields. The current header identity is for demonstration only; there is no production authentication, rate limiting, migration system, or payment integration. SQLite and an in process scheduler suit a single local worker. No live market data or personalized advice is available. Gemini and Docker runtime behavior remain externally unverified if credentials or Docker engine are unavailable. The original product and Tasks 0 and 1 were not completed or represented here.

Read [specific design decisions](docs/decisions.md) and [the AI disclosure](docs/ai-disclosure.md). The optional read only reconciliation utility detects selected ledger anomalies; it is not a financial settlement system.
