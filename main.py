"""BarakahLoop - fund iftar plates, and share what's left.

Entry point of the web app. Run locally with:
    uvicorn main:app --reload
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

import fx
from routes import common, donor, masjid, receiver
from seed import seed_if_empty
from services import RuleError
from web import BASE_DIR, WrongRole, flash, go, render


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_if_empty()  # create tables and demo data on first start
    if not os.environ.get("NO_FX_WARMUP"):
        fx.warm_up()  # load exchange rates in the background
    yield


app = FastAPI(title="BarakahLoop", lifespan=lifespan)

# Signed cookie session stores the chosen role (no passwords in this demo).
# On Hugging Face Spaces the app is shown inside an iframe on huggingface.co, so the cookie
# must be allowed cross-site (SameSite=None, HTTPS only). Locally we keep the normal setting.
ON_SPACES = bool(os.environ.get("SPACE_ID"))
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET", "dev-only-secret"),
    same_site="none" if ON_SPACES else "lax",
    https_only=ON_SPACES,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

app.include_router(common.router)
for r in (masjid, donor, receiver):
    app.include_router(r.router)


@app.exception_handler(WrongRole)
async def wrong_role_handler(request: Request, exc: WrongRole):
    flash(request, "Please choose the right role to open that page.", "warning")
    return go("/")


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    # Friendly page for "not found" and other HTTP errors.
    message = "We could not find that page." if exc.status_code == 404 else "Something went wrong with that request."
    return render(request, "error.html", message=message, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # A form was sent with a missing or wrong value (e.g. letters in a number box).
    flash(request, "Please check the form: a value was missing or not valid.", "danger")
    return go(request.headers.get("referer") or "/")


@app.exception_handler(RuleError)
async def rule_error_handler(request: Request, exc: RuleError):
    # A broken rule outside a form (e.g. a wrong id): show it and go back.
    flash(request, str(exc), "danger")
    return go(request.headers.get("referer") or "/")
