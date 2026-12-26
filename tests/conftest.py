from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.clock import FixedClock
from app.database import Base, make_engine
from app.main import app, get_clock, get_db, get_price
from app.services.pricing import PriceProvider


@pytest.fixture
def env(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    clock = FixedClock(datetime(2028, 1, 30, 12, tzinfo=timezone.utc))
    price = PriceProvider()

    def db_dep():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[get_clock] = lambda: clock
    app.dependency_overrides[get_price] = lambda: price
    yield TestClient(app, headers={"X-User-ID": "alice"}), factory, clock, price
    app.dependency_overrides.clear()
    engine.dispose()
