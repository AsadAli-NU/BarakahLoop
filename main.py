"""BarakahLoop - fund iftar plates, and share what's left.

Entry point of the web app. Run locally with:
    uvicorn main:app --reload
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from routes import common, donor, masjid, receiver
from seed import seed_if_empty
from services import RuleError
from web import WrongRole, flash, go


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_if_empty()  # create tables and demo data on first start
    yield


app = FastAPI(title="BarakahLoop", lifespan=lifespan)

# Signed cookie session stores the chosen role (no passwords in this demo).
app.add_middleware(SessionMiddleware, secret_key=os.environ.get("SESSION_SECRET", "dev-only-secret"))
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(common.router)
for r in (masjid, donor, receiver):
    app.include_router(r.router)


@app.exception_handler(WrongRole)
async def wrong_role_handler(request: Request, exc: WrongRole):
    flash(request, "Please choose the right role to open that page.", "warning")
    return go("/")


@app.exception_handler(RuleError)
async def rule_error_handler(request: Request, exc: RuleError):
    # A broken rule outside a form (e.g. a wrong id): show it and go back.
    flash(request, str(exc), "danger")
    return go(request.headers.get("referer") or "/")
