"""BarakahLoop - fund iftar plates, and share what's left.

Entry point of the web app. Run locally with:
    uvicorn main:app --reload
"""
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(title="BarakahLoop")


@app.get("/", response_class=HTMLResponse)
def home():
    # Phase 1: a simple page to prove the app runs.
    return "<h1>Hello from BarakahLoop</h1><p>Fund iftar plates, and share what's left.</p>"
