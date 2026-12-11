from core.errors import DomainError
from domain import scans
from domain.contracts import ArchiveIn


def sign(conn, scan, body: ArchiveIn, actor):
    if scan["status"]!="mapped":
        raise DomainError(409,"A stable, unarchived map is required for filing")
    latest=conn.execute(
        "SELECT * FROM retake_proofs WHERE scan_id=%s ORDER BY recorded_at DESC,code DESC LIMIT 1",(scan["id"],),
    ).fetchone()
    if latest is None or latest["code"]!=body.proof_code:
        raise DomainError(409,"The latest same-frame proof must match the archive proof code")
    review_state=latest.get("review_state","recorded")
    if review_state=="reread_required":
        raise DomainError(409,"A critical proof waiting for standard-lamp reread cannot be signed away")
    if review_state in ("returned","reread_returned"):
        raise DomainError(409,"The proof was determined out of tolerance and must be returned")
    if review_state not in ("recorded","signable","reread_signed"):
        raise DomainError(409,"The proof has not completed the light-box review")
    if latest["verdict"]!="pass":
        raise DomainError(409,"The latest same-frame proof must pass both reference and flash checks")
    if latest["recorder"]==actor:
        raise DomainError(409,"The proof recorder cannot also sign the archive card")
    conn.execute("INSERT INTO archive_retake_cards(scan_id,proof_code,signed_by,archive_label) VALUES (%s,%s,%s,%s)",
                 (scan["id"],body.proof_code,actor,body.archive_label))
    conn.execute("UPDATE contact_scans SET status='archived' WHERE id=%s",(scan["id"],))
    return scans.detail(conn,scan["id"])
