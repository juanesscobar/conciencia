"""CIA read-only API (v10.1). No writes, no CRM duplication."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.auth import get_current_user
from app.modules.cia import service

router = APIRouter(
    prefix="/api/v1/cia",
    tags=["cia"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return service.overview(db)


@router.get("/leadhunter")
def leadhunter(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
):
    return service.list_prospects(db, limit=limit, offset=offset, status=status)


@router.get("/campaigns")
def campaigns():
    return service.campaigns_overview()
