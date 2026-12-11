from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import frames

router=APIRouter(prefix="/frames",tags=["Projection archive frames"])


@router.get("/{code}")
def detail(code: str,_=Depends(allow())):
    with transaction() as conn:
        return frames.frame(conn,code)
