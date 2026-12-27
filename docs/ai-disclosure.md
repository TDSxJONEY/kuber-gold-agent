# AI assistance disclosure

Codex assisted with implementing, testing, and documenting this repository. That includes the FastAPI routes, SQLAlchemy models, financial calculations, SIP scheduler and lifecycle, conversation routing, test suite, verification script, Docker and CI files, and this documentation. The candidate should review and understand every part before submission.

## Concrete error caught during development

The initial Codex-written precision tests contained inconsistent wrong expectations for the rounding residual at INR 333.33 and INR 7,500/g: the integer-unit assertion implied INR 3.33, while the receipt assertion expected INR 0.333. The test run failed. Crediting 0.0444 g has reference value INR 333.00, so the correct residual is INR 0.33. Codex corrected the independently stated expected values in `tests/test_money.py` and `tests/test_purchases.py`, then reran the suite. The source settlement arithmetic was already correct. This illustrates that AI-written test expectations can be wrong even when the implementation is right; a failing test still needs an independent arithmetic check.

Codex also initially allowed a `ValueError` from an invalid chat amount to escape as a server error. The required input tests exposed it. The corrected amount boundary converts that validation error into a user facing domain error. The fix keeps malformed financial input from producing a 500 response.

## Candidate review to complete

Joney should review the code and recording, then add his own account of any changes or corrections he makes. No candidate authored correction is claimed here. Live Gemini behavior, Docker runtime, and any account specific submission steps should only be described as verified after Joney performs them.
