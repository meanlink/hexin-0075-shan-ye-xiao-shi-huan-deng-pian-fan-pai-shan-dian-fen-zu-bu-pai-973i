from core.errors import DomainError
from domain import lightbox
from domain.contracts import ProofIn


def verify(conn, scan, body: ProofIn, actor):
    if scan["status"] != "mapped":
        raise DomainError(409, "Only a mapped contact scan can receive a local proof")
    if scan["frame_code"] != body.frame_code:
        raise DomainError(409, "Retake proof must be cut from the same slide frame")
    if scan["selected_cluster"] is not None and scan["selected_cluster"] != body.cluster_no:
        raise DomainError(409, "Keep the target zone fixed after the first recorded retake")
    target = conn.execute("SELECT * FROM flash_clusters WHERE scan_id=%s AND cluster_no=%s",
                          (scan["id"], body.cluster_no)).fetchone()
    if target is None:
        raise DomainError(404, "Selected projected light leak region does not exist")
    control = conn.execute("SELECT * FROM control_strips WHERE frame_code=%s AND code=%s",
                           (body.frame_code, body.control_code)).fetchone()
    if control is None:
        raise DomainError(404, "Control strip does not belong to this slide frame")
    conflict = conn.execute("SELECT position FROM flash_points WHERE scan_id=%s AND x BETWEEN %s AND %s LIMIT 1",
                            (scan["id"],control["x_left"],control["x_right"])).fetchone()
    if conflict:
        raise DomainError(409, "The reference strip must avoid all mapped flash points")
    if abs(body.measured_density-control["baseline_density"])>25:
        verdict="control_drift"
    else:
        verdict="flash_remains" if body.remaining_flashes>1 else "pass"
    conn.execute("UPDATE contact_scans SET selected_cluster=%s WHERE id=%s",(body.cluster_no,scan["id"]))
    proof=conn.execute(
        "INSERT INTO retake_proofs(code,scan_id,frame_code,cluster_no,control_code,measured_density,"
        "remaining_flashes,verdict,recorder) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.code,scan["id"],body.frame_code,body.cluster_no,body.control_code,body.measured_density,
         body.remaining_flashes,verdict,actor),
    ).fetchone()
    if any(getattr(body, name, None) is not None for name in
           ("reel_code", "reel_no", "tray_code", "frame_position", "border_density", "edge_density",
            "standard_code", "standard_nominal", "standard_value", "nominal_density",
            "head_reading", "head_density", "reel_head_reading", "tail_reading", "tail_density",
            "reel_tail_reading", "usage_note", "note", "annotation", "priority", "urgency",
            "shift_key", "calibration")) or (body.model_extra or {}):
        proof = lightbox.apply_proof_input(conn, proof, body, actor)
    return proof
