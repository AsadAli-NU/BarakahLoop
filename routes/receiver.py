"""Pages for the receiver role."""
from fastapi import APIRouter, Request

from web import render, require_role

router = APIRouter(prefix="/receiver")


@router.get("")
def receiver_home(request: Request):
    require_role(request, "receiver")
    return render(request, "placeholder.html", heading="Receiver area")
