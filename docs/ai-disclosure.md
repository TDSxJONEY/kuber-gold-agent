# AI Assistance Disclosure

## Tools Used

I used OpenAI Codex to accelerate implementation, testing, debugging, 
and documentation throughout the project.

AI assistance covered:

- FastAPI routes and database models.
- Conversational intent classification and Gemini integration.
- Financial calculations and transaction validation.
- SIP scheduling and lifecycle management.
- Automated tests and end-to-end verification.
- Docker configuration, CI workflows, and documentation.

The implementation follows explicit engineering requirements around 
financial precision, deterministic transaction execution, database-backed 
idempotency, and failure recovery.

## Where AI Output Needed Correction

### 1. Incorrect Rounding Expectations

The initial AI-generated tests contained inconsistent expectations 
for a purchase of INR 333.33 at a reference price of INR 7,500 per gram.

With gold quantities rounded down to four decimal places:

| Parameter | Value |
|---|---:|
| Purchase amount | INR 333.33 |
| Gold price per gram | INR 7,500.00 |
| Gold credited | 0.0444 g |
| Value of credited gold | INR 333.00 |
| Residual amount | INR 0.33 |

The initial test assertions incorrectly expected different residual 
amounts. Independent arithmetic verification showed that the settlement 
implementation was correct, but the test expectations were not.

The assertions were corrected in `tests/test_money.py` and 
`tests/test_purchases.py`, and the test suite was rerun successfully.

This demonstrated why AI-generated test expectations require the same 
level of scrutiny as implementation code, especially when dealing with 
financial calculations.

### 2. Invalid Financial Input Handling

The initial conversation implementation allowed a `ValueError` from 
an invalid purchase amount to propagate as an internal server error.

The validation boundary was updated to convert that exception into 
an explicit domain error.

Malformed financial requests now receive a meaningful validation 
response instead of an HTTP 500.

This correction improved both API reliability and the handling of 
unexpected conversational inputs.

## Verification

The implementation was validated through:

- 38 passing automated tests.
- Ruff linting and formatting checks.
- End-to-end purchase and SIP execution.
- Database-backed duplicate transaction prevention.
- Price provider failure and recovery scenarios.
- A rounding mutation test confirming that incorrect financial 
  calculations are detected by the test suite.
- A live Uvicorn application smoke test.

## Limitations

- Live Gemini integration has not been verified with an API key.
- Docker Compose configuration was validated, but container runtime 
  verification remains pending.
- Gold prices and financial transactions are simulated.
- Production authentication and payment gateway integration are 
  outside the current scope.