from fastapi import APIRouter, Depends, Response
from fastapi import Query

from core.access import allow
from core.db import transaction
from domain import lightbox
from domain.contracts import RereadRequestIn, RereadResolveIn, RereadShiftIn

router = APIRouter(tags=["Light-box reel review and standard-lamp reread"])


@router.post("/reels/{reel_code}/review", status_code=200)
@router.post("/reels/{reel_code}/check", status_code=200)
@router.post("/lightbox/reels/{reel_code}/review", status_code=200)
@router.post("/contact-scans/reels/{reel_code}/review", status_code=200)
def review_reel(reel_code: str, _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return lightbox.review_reel(conn, reel_code)


@router.get("/reels/{reel_code}")
@router.get("/lightbox/reels/{reel_code}")
@router.get("/contact-scans/reels/{reel_code}")
def reel_detail(reel_code: str, _user=Depends(allow())):
    with transaction() as conn:
        return lightbox.get_reel(conn, reel_code)


@router.post("/reels/{reel_code}/reread-shifts", status_code=201)
def open_reread_shift(reel_code: str, body: RereadShiftIn,
                       _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return lightbox.open_shift(conn, reel_code, body.shift_key, body.capacity, body.note)


@router.get("/reels/{reel_code}/reread-candidates")
def reread_candidates(reel_code: str, shift_key: str | None = Query(default=None),
                      _user=Depends(allow())):
    with transaction() as conn:
        return lightbox.candidates(conn, reel_code, shift_key)


def _claim_payload(reel_code: str, body: RereadRequestIn):
    if not body.proof_code:
        from core.errors import DomainError
        raise DomainError(422, "proof_code is required for a reel reread claim")
    if body.shift_key is None and body.shift_date and body.shift_label:
        body.shift_key = f"{body.shift_date}-{body.shift_label}"
    return body


@router.post("/reels/{reel_code}/reread-claims")
@router.post("/lightbox/reels/{reel_code}/reread-claims")
def claim_reel_reread(reel_code: str, body: RereadRequestIn, response: Response,
                      user=Depends(allow("operator", "admin"))):
    body = _claim_payload(reel_code, body)
    with transaction() as conn:
        request, created = lightbox.claim_reread(
            conn, body.scan_id, body.proof_code, body, user["id"])
        if request["reel_code"] != reel_code:
            from core.errors import DomainError
            raise DomainError(404, "Proof does not belong to this reel")
        response.status_code = 201 if created else 200
        return {"created": created, "replayed": not created, "grant": request, "request": request}


@router.post("/reels/{reel_code}/reread-requests")
@router.post("/lightbox/reels/{reel_code}/reread-requests")
def submit_reel_reread(reel_code: str, body: RereadRequestIn, response: Response,
                       user=Depends(allow("operator", "admin"))):
    body = _claim_payload(reel_code, body)
    with transaction() as conn:
        request, created = lightbox.submit_reread_request(
            conn, body.scan_id, body.proof_code, body, user["id"])
        if request["reel_code"] != reel_code:
            from core.errors import DomainError
            raise DomainError(404, "Proof does not belong to this reel")
        response.status_code = 201 if created else 200
        return {"created": created, "replayed": not created, "request": request, "grant": request}


@router.post("/reread-requests/{request_id}/resolve")
@router.post("/reread-grants/{request_id}/resolve")
def resolve_request(request_id: int, body: RereadResolveIn,
                    user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return lightbox.resolve_reread(conn, request_id, body, user["id"])


@router.post("/contact-scans/{item}/proofs/{proof_code}/reread-claims")
def claim_scan_proof_reread(item: int, proof_code: str, body: RereadRequestIn,
                            response: Response, user=Depends(allow("operator", "admin"))):
    if body.scan_id is None:
        body.scan_id = item
    with transaction() as conn:
        request, created = lightbox.claim_reread(conn, item, proof_code, body, user["id"])
        response.status_code = 201 if created else 200
        return {"created": created, "replayed": not created, "grant": request, "request": request}


@router.post("/contact-scans/{item}/proofs/{proof_code}/reread-requests")
def submit_scan_proof_reread(item: int, proof_code: str, body: RereadRequestIn,
                             response: Response, user=Depends(allow("operator", "admin"))):
    if body.scan_id is None:
        body.scan_id = item
    with transaction() as conn:
        request, created = lightbox.submit_reread_request(conn, item, proof_code, body, user["id"])
        response.status_code = 201 if created else 200
        return {"created": created, "replayed": not created, "request": request, "grant": request}


@router.post("/contact-scans/{item}/proofs/{proof_code}/reread/resolve")
def resolve_scan_proof_reread(item: int, proof_code: str, body: RereadResolveIn,
                               user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return lightbox.resolve_proof_reread(conn, item, proof_code, body, user["id"])


@router.post("/contact-scans/{item}/lightbox-review")
@router.post("/contact-scans/{item}/review")
def review_scan_reel(item: int, _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        proof = conn.execute(
            "SELECT reel_code FROM retake_proofs WHERE scan_id=%s AND reel_code IS NOT NULL "
            "ORDER BY recorded_at DESC, code DESC LIMIT 1", (item,)).fetchone()
        if proof is None:
            from core.errors import DomainError
            raise DomainError(409, "This scan has no light-box reel voucher")
        return lightbox.review_reel(conn, proof["reel_code"])


@router.post("/contact-scans/{item}/proofs/{proof_code}/review")
def review_scan_proof(item: int, proof_code: str,
                      _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return lightbox.review_proof(conn, item, proof_code)


@router.get("/reread-rosters/{reel_code}/{shift_key}")
def reread_roster_view(reel_code: str, shift_key: str, _user=Depends(allow())):
    with transaction() as conn:
        view = lightbox.get_reel(conn, reel_code)
        shift = next((item for item in view["shifts"] if item["shift_key"] == shift_key), None)
        if shift is None:
            from core.errors import DomainError
            raise DomainError(404, "Standard-lamp reread shift was not opened")
        return {**shift, "reel_code": reel_code, "queue": view["queue"],
                "candidates": lightbox.candidates(conn, reel_code, shift_key)["waiting"]}


@router.get("/reread-rosters/{reel_code}/{shift_key}/candidates")
def reread_roster_candidates(reel_code: str, shift_key: str, _user=Depends(allow())):
    with transaction() as conn:
        return lightbox.candidates(conn, reel_code, shift_key)


@router.post("/reread-rosters/{reel_code}/{shift_key}/claims")
def claim_reread_roster(reel_code: str, shift_key: str, body: RereadRequestIn,
                        response: Response, user=Depends(allow("operator", "admin"))):
    body.shift_key = shift_key
    if not body.proof_code:
        from core.errors import DomainError
        raise DomainError(422, "proof_code is required for a reread roster claim")
    with transaction() as conn:
        request, created = lightbox.claim_reread(
            conn, body.scan_id, body.proof_code, body, user["id"])
        if request["reel_code"] != reel_code:
            from core.errors import DomainError
            raise DomainError(404, "Proof does not belong to this reel")
        response.status_code = 201 if created else 200
        return {"created": created, "replayed": not created, "grant": request, "request": request}
