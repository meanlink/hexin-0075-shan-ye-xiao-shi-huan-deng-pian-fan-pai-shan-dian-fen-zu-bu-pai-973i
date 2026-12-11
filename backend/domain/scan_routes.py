from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import archive, intake, proofs, scans
from domain.contracts import ArchiveIn, ProofIn, ScanIn

router=APIRouter(prefix="/contact-scans",tags=["Flash clustering and local retake proof"])


@router.post("",status_code=202)
def submit(body: ScanIn,user=Depends(allow("operator"))):
    with transaction() as conn:
        return intake.register(conn,body,user["id"])


@router.get("/{item}")
def detail(item: int,_=Depends(allow())):
    with transaction() as conn:
        return scans.detail(conn,item)


@router.post("/{item}/proofs",status_code=201)
def record(item: int,body: ProofIn,user=Depends(allow("operator"))):
    with transaction() as conn:
        return proofs.verify(conn,scans.scan(conn,item,lock=True),body,user["id"])


@router.post("/{item}/archive")
def file_card(item: int,body: ArchiveIn,user=Depends(allow("admin"))):
    with transaction() as conn:
        return archive.sign(conn,scans.scan(conn,item,lock=True),body,user["id"])
