"""Pages for the donor role."""
from fastapi import APIRouter, Request

from web import render, require_role

router = APIRouter(prefix="/donor")


@router.get("")
def donor_home(request: Request):
    require_role(request, "donor")
    return render(request, "placeholder.html", heading="Donor area")
