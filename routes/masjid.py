"""Pages for the masjid role."""
from fastapi import APIRouter, Request

from web import render, require_role

router = APIRouter(prefix="/masjid")


@router.get("")
def masjid_home(request: Request):
    require_role(request, "masjid")
    return render(request, "placeholder.html", heading="Masjid area")
