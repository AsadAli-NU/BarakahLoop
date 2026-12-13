"""Test setup: use a separate SQLite file and fresh seed data for every test."""
import os
import sys
import tempfile
from pathlib import Path

# Must be set BEFORE the app modules are imported.
TEST_DB = Path(tempfile.gettempdir()) / "barakahloop_test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["NO_FX_WARMUP"] = "1"  # tests never call the real exchange-rate service
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

import services  # noqa: E402
from database import engine  # noqa: E402
from models import Night  # noqa: E402
from seed import reset_demo  # noqa: E402


@pytest.fixture
def session():
    reset_demo()
    with Session(engine) as s:
        yield s


@pytest.fixture
def night12(session):
    from seed import demo_ids
    return session.exec(select(Night).where(Night.title == "Night 12",
                                            Night.masjid_id == demo_ids(session)["masjid_id"])).one()


@pytest.fixture
def client():
    from main import app
    reset_demo()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def clock(monkeypatch):
    """Move time forward: clock.forward(hours=2, minutes=1)."""
    from datetime import timedelta
    real_now = services.now

    class Clock:
        offset = timedelta()

        def forward(self, **kw):
            self.offset += timedelta(**kw)

    c = Clock()
    monkeypatch.setattr(services, "now", lambda: real_now() + c.offset)
    return c


FAKE_RATES = {"USD": 1.0, "PKR": 280.0, "GBP": 0.8, "MYR": 4.0, "CAD": 1.4, "EUR": 0.9}


@pytest.fixture(autouse=True)
def fake_rates(monkeypatch):
    """Fixed exchange rates so tests are repeatable and offline."""
    import fx
    monkeypatch.setattr(fx, "get_rates", lambda: FAKE_RATES)
