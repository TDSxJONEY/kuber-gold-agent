# Decision log

These are implementation decisions for this repository, based on the written assignment requirements. They are not observations of the original product.

## 1. FastAPI for the HTTP boundary

- **Context:** Evaluators need an inspectable, versioned API and request validation.
- **Decision:** FastAPI with Pydantic request schemas and Swagger UI.
- **Alternative:** Flask plus manual schema and documentation wiring.
- **Reason:** FastAPI supplies validation and OpenAPI with less application code.
- **Tradeoff:** The dependency injection and lifespan conventions require familiarity with FastAPI.

## 2. SQLite for a single local worker

- **Context:** The demo must run without external infrastructure and retain data across restarts.
- **Decision:** SQLite with foreign keys, busy timeout, unique constraints, and `BEGIN IMMEDIATE` for writes.
- **Alternative:** PostgreSQL.
- **Reason:** A single local service can run with one file and no account setup.
- **Tradeoff:** High write concurrency and multi worker scheduling are not validated; production would need a stronger database and migrations.

## 3. Integer financial units

- **Context:** A one paise or 0.0001 g rounding error changes a receipt.
- **Decision:** Store amount and price in paise, gold in 0.0001 g units, and use `Decimal` at conversion boundaries.
- **Alternative:** Floating point columns and arithmetic.
- **Reason:** Integer units make the settlement result reproducible and auditable.
- **Tradeoff:** Conversion functions and the explicit residual need careful documentation.

## 4. Full amount charged with disclosed residual

- **Context:** Four decimal gold units often cannot exactly represent the requested rupee amount.
- **Decision:** Round gold down, record the full simulated charge and disclose unallocated residual value in the receipt and ledger.
- **Alternative:** Simulate a refund or balance account.
- **Reason:** The assignment does not require a wallet, and the residual is visible rather than silently lost.
- **Tradeoff:** The simulated buyer does not receive gold or a refund for the residual; a real product needs a contractual settlement policy.

## 5. Confirmation before conversational purchase

- **Context:** A question about buying gold and an instruction to buy can sound similar.
- **Decision:** Chat purchase requests create a five minute quote; a later confirmation performs the transaction.
- **Alternative:** Execute immediately from a model classified purchase intent.
- **Reason:** An explicit user action and a deterministic quote check separate interpretation from authorization.
- **Tradeoff:** It adds a step and requires pending quote management.

## 6. Database backed operation identity

- **Context:** HTTP and scheduler retries can arrive after process restart or concurrently.
- **Decision:** Scope idempotency keys by user and operation, store a request fingerprint, and enforce uniqueness in SQLite.
- **Alternative:** An in memory set of seen requests.
- **Reason:** The database remains authoritative across retries and restarts.
- **Tradeoff:** SQLite serializes writes; larger deployments need a different concurrency design.

## 7. Hybrid conversation routing

- **Context:** Natural language is useful for interpretation, but transaction rules must be exact.
- **Decision:** Recognize obvious commands deterministically, use validated Gemini output only for educational responses, and keep an offline fallback.
- **Alternative:** A free form LLM agent with direct transaction tools.
- **Reason:** The service owns the price, ownership, status, and ledger result.
- **Tradeoff:** The fallback has limited language coverage and the Gemini integration was not live verified.

## 8. Fixed reference price

- **Context:** Automated tests need a reproducible quote without a live pricing dependency.
- **Decision:** Use a configurable fixed simulated price and fail closed when the provider is unavailable.
- **Alternative:** Call a market data API.
- **Reason:** Deterministic tests can prove exact rounding and outage recovery offline.
- **Tradeoff:** The quote is not suitable for real trading or current market advice.

## 9. Calendar dates and injected clock

- **Context:** A plan anchored to the 31st must recover that day after February, and tests must cross months quickly.
- **Decision:** Store the anchor day separately, calculate business dates in Asia/Kolkata, and inject a controllable clock.
- **Alternative:** Add one month to the previously clipped day or wait for real dates.
- **Reason:** A separate anchor preserves the schedule and makes month end tests deterministic.
- **Tradeoff:** Day level scheduling omits a user selected execution time.

## 10. JSON audit events

- **Context:** Reviewers need to trace quote, purchase, and SIP events by user and request.
- **Decision:** Emit newline JSON events with user, request, operation, and status identifiers where available.
- **Alternative:** Free form text logs.
- **Reason:** The events can be filtered with a small cross platform Python utility.
- **Tradeoff:** There is no production log aggregation or retention policy.
