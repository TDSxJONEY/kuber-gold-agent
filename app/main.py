from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.clock import Clock
from app.core.errors import DomainError
from app.core.logging import audit
from app.database import Base, SessionLocal, engine
from app.models import SIP, Transaction
from app.services.conversation import chat
from app.services.pricing import PriceProvider
from app.services.purchases import purchase, receipt
from app.services.sips import change_status, create_sip, execute_due, sip_receipt


def get_db():
    with SessionLocal() as db:
        yield db


def get_price():
    return PriceProvider()


def get_clock():
    return Clock()


def identity(
    x_user_id: Annotated[str, Header(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")],
):
    return x_user_id


DB = Annotated[Session, Depends(get_db)]
Price = Annotated[PriceProvider, Depends(get_price)]
Time = Annotated[Clock, Depends(get_clock)]
Identity = Annotated[str, Depends(identity)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatRequest(Strict):
    message: str = Field(min_length=1, max_length=2000)
    request_id: str = Field(min_length=1, max_length=100)


class PurchaseRequest(Strict):
    amount_inr: str
    idempotency_key: str = Field(min_length=1, max_length=100)
    quote_id: str | None = None


class SIPRequest(Strict):
    amount_inr: str
    frequency: str
    start_date: date
    anchor_day: int | None = Field(default=None, ge=1, le=31)
    idempotency_key: str = Field(min_length=1, max_length=100)


def scheduled_run():
    with SessionLocal() as db:
        try:
            execute_due(db, PriceProvider(), Clock())
        except Exception:
            audit("scheduler_error", error_code="UNEXPECTED_ERROR")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    scheduler = None
    if settings.scheduler_enabled:
        scheduler = BackgroundScheduler(timezone="Asia/Kolkata")
        scheduler.add_job(scheduled_run, "interval", minutes=1, max_instances=1, coalesce=True)
        scheduler.start()
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Kuber Gold Agent", version="1.0", lifespan=lifespan)


@app.exception_handler(DomainError)
async def domain_error(_, exc: DomainError):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(db: DB):
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/api/v1/chat")
def conversation(request: ChatRequest, db: DB, user_id: Identity, price: Price, clock: Time):
    return chat(db, user_id, request.message, request.request_id, price, clock)


@app.post("/api/v1/purchases", status_code=201)
def purchase_endpoint(
    request: PurchaseRequest, db: DB, user_id: Identity, price: Price, clock: Time
):
    try:
        return receipt(
            purchase(
                db,
                user_id,
                request.amount_inr,
                request.idempotency_key,
                price,
                clock,
                request.quote_id,
            )
        )
    except DomainError as exc:
        audit(
            "purchase_rejected",
            user_id=user_id,
            idempotency_key=request.idempotency_key,
            error_code=str(exc.status),
        )
        raise


@app.get("/api/v1/purchases/{transaction_id}")
def purchase_detail(transaction_id: str, db: DB, user_id: Identity):
    tx = db.get(Transaction, transaction_id)
    if not tx or tx.user_id != user_id:
        raise HTTPException(404, "Transaction not found")
    return receipt(tx)


@app.get("/api/v1/users/{user_id}/ledger")
def ledger(user_id: str, db: DB, caller: Identity):
    if caller != user_id:
        raise HTTPException(403, "User mismatch")
    return [
        receipt(tx)
        for tx in db.scalars(
            select(Transaction)
            .where(Transaction.user_id == user_id)
            .order_by(Transaction.created_at, Transaction.id)
        ).all()
    ]


@app.post("/api/v1/sips", status_code=201)
def create_sip_endpoint(request: SIPRequest, db: DB, user_id: Identity, clock: Time):
    return sip_receipt(
        create_sip(
            db,
            user_id,
            request.amount_inr,
            request.frequency,
            request.start_date,
            request.idempotency_key,
            clock,
            request.anchor_day,
        )
    )


@app.get("/api/v1/users/{user_id}/sips")
def list_sips(user_id: str, db: DB, caller: Identity):
    if caller != user_id:
        raise HTTPException(403, "User mismatch")
    return [sip_receipt(s) for s in db.scalars(select(SIP).where(SIP.user_id == user_id)).all()]


@app.get("/api/v1/sips/{sip_id}")
def sip_detail(sip_id: str, db: DB, user_id: Identity):
    sip = db.get(SIP, sip_id)
    if not sip or sip.user_id != user_id:
        raise HTTPException(404, "SIP not found")
    return sip_receipt(sip)


@app.post("/api/v1/sips/{sip_id}/{action}")
def sip_action(sip_id: str, action: str, db: DB, user_id: Identity, clock: Time):
    if action not in {"pause", "resume", "cancel"}:
        raise HTTPException(404, "Unknown action")
    return sip_receipt(change_status(db, sip_id, user_id, action, clock))
