"""Light-box drift correction, reel review and standard-lamp reread queue.

The story's measurement model is intentionally additive and bounded:

* the replacement light box changes a reading by the same number of grid
  units for the standard strip and the same-frame border strip;
* the standard strip's nominal value is the unchanged reference;
* the head/tail standard readings bracket the lamp change inside one reel.

For a border raw reading ``b`` and standard nominal ``n`` with head/tail
readings ``h/t``, the possible lamp offsets are
``[min(h, t)-n, max(h, t)-n]``.  Subtracting that interval from ``b`` gives
the possible original-scale border density interval.  It is:

* wholly inside ``baseline ± 25``  -> ``signable``;
* wholly outside that band          -> ``returned``;
* crossing a tolerance boundary     -> ``reread_required``.

The queue uses PostgreSQL row/advisory locks and unique request keys so
concurrent submissions and disconnected retries cannot reserve a slot
twice.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Iterable

from psycopg.errors import UniqueViolation

from core.errors import DomainError

TOLERANCE = 25
MAX_FLASHES = 1

STATE_RECORDED = "recorded"
STATE_SIGNABLE = "signable"
STATE_RETURNED = "returned"
STATE_REREAD = "reread_required"
STATE_REREAD_SIGNED = "reread_signed"
STATE_REREAD_RETURNED = "reread_returned"

DECISION_SIGN = "sign"
DECISION_RETURN = "return"
DECISION_REREAD = "reread"

# A deterministic display/queue ordering for the two deadline-like notes in
# the scenario.  Claim allocation itself is serialized by the reel/shift lock;
# this rank is used for candidate views and tie-breaking.
PRIORITY_KEYWORDS: tuple[tuple[str, int], ...] = (
    ("今晚归还", 100),
    ("今晚出借", 100),
    ("归还出借", 100),
    ("归还", 95),
    ("出借", 95),
    ("当天上展", 90),
    ("当日上展", 90),
    ("今天上展", 90),
    ("上展", 88),
    ("展览", 85),
    ("展出", 85),
    ("开幕", 80),
    ("urgent", 70),
    ("high", 60),
    ("紧急", 70),
    ("急件", 70),
)

_CALIBRATION_KEYS = {
    "reel_code": ("reel_code", "reel_no", "tray_code", "disk_code", "reel", "pan_code", "盘号"),
    "frame_position": ("frame_position", "position", "ordinal", "frame_no", "底片序号", "帧序"),
    "border_density": ("border_density", "edge_density", "border_reading", "edge_reading",
                        "frame_border_density", "边栏密度", "边栏读数"),
    "standard_code": ("standard_code", "control_standard_code", "standard_strip_code", "标准片号", "标准片编码"),
    "standard_nominal": ("standard_nominal", "standard_value", "standard_baseline", "nominal_density",
                         "standard_nominal_density", "标准片标称值", "标称值"),
    "head_reading": ("head_reading", "head_density", "reel_head_reading", "head_value",
                     "盘头读数", "盘头密度", "头读数"),
    "tail_reading": ("tail_reading", "tail_density", "reel_tail_reading", "tail_value",
                     "盘尾读数", "盘尾密度", "尾读数"),
    "usage_note": ("usage_note", "note", "annotation", "remark", "memo", "purpose",
                   "凭证注明", "备注", "说明", "用途"),
    "priority": ("priority", "urgency", "priority_rank", "level", "priority_level",
                 "优先级", "紧急程度", "注明"),
}


def normalize_key(key: Any) -> str:
    return "".join(ch for ch in str(key).strip().lower() if ch not in "_- \t\r\n.:：")


def as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    text = str(value).strip()
    try:
        return int(text)
    except ValueError:
        try:
            return int(round(float(text)))
        except ValueError:
            return None


def as_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _source_maps(body: Any) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    if body is not None:
        dump = getattr(body, "model_dump", None)
        if callable(dump):
            try:
                sources.append(dump())
            except Exception:
                pass
        extra = getattr(body, "model_extra", None)
        if isinstance(extra, dict):
            sources.append(extra)
        calibration = getattr(body, "calibration", None)
        if isinstance(calibration, dict):
            sources.append(calibration)
    return sources


def pick_field(body: Any, canonical: str) -> Any:
    wanted = {normalize_key(name) for name in _CALIBRATION_KEYS[canonical]}
    for source in _source_maps(body):
        for key, value in source.items():
            if normalize_key(key) in wanted and value is not None:
                return value
    # Declared Pydantic attributes are included in model_dump, but keep this
    # fallback for lightweight callers passing ordinary objects.
    for name in _CALIBRATION_KEYS[canonical]:
        value = getattr(body, name, None)
        if value is not None:
            return value
    return None


def extract_calibration(body: Any) -> dict[str, Any]:
    """Extract the paper-form field spellings used by different callers."""
    measured = getattr(body, "measured_density", None)
    border = as_int(pick_field(body, "border_density"))
    if border is None:
        border = as_int(measured)
    note = as_text(pick_field(body, "usage_note"))
    priority_text = as_text(pick_field(body, "priority"))
    return {
        "reel_code": as_text(pick_field(body, "reel_code")),
        "frame_position": as_int(pick_field(body, "frame_position")),
        "border_density": border,
        "standard_code": as_text(pick_field(body, "standard_code")),
        "standard_nominal": as_int(pick_field(body, "standard_nominal")),
        "head_reading": as_int(pick_field(body, "head_reading")),
        "tail_reading": as_int(pick_field(body, "tail_reading")),
        "usage_note": note,
        "priority": priority_text,
        "priority_rank": priority_rank(note, priority_text),
    }


def priority_rank(usage_note: str | None = None, priority: str | int | None = None) -> int:
    """Return a deterministic urgency rank; larger means earlier in queue."""
    if isinstance(priority, int):
        return max(0, min(1000, priority))
    if priority is not None:
        text = str(priority).strip().lower()
        numeric = as_int(text)
        if numeric is not None and str(numeric) == text.strip():
            return max(0, min(1000, numeric))
        if text in {"return_tonight", "tonight_return", "loan_return_tonight", "return"}:
            return 100
        if text in {"exhibition_today", "today_exhibition", "exhibit_today", "exhibition"}:
            return 90
        if text in {"urgent", "high", "p1"}:
            return 70
    combined = f"{usage_note or ''} {priority or ''}"
    for keyword, rank in PRIORITY_KEYWORDS:
        if keyword in combined:
            return rank
    return 0


def drift_interval(border_density: int, standard_nominal: int,
                  head_reading: int, tail_reading: int) -> dict[str, int]:
    """Return the possible original-scale border-density interval."""
    drift_head = head_reading - standard_nominal
    drift_tail = tail_reading - standard_nominal
    drift_low = min(drift_head, drift_tail)
    drift_high = max(drift_head, drift_tail)
    # observed = original_equivalent + lamp_offset
    corrected_low = border_density - drift_high
    corrected_high = border_density - drift_low
    return {
        "drift_low": drift_low,
        "drift_high": drift_high,
        "corrected_low": corrected_low,
        "corrected_high": corrected_high,
    }


def classify_interval(baseline_density: int, interval: Iterable[int],
                      remaining_flashes: int = 0, tolerance: int = TOLERANCE) -> tuple[str, str, str]:
    """Classify one proof.

    Returns ``(review_state, legacy_verdict, reason)``.
    """
    low, high = list(interval)
    if remaining_flashes is not None and remaining_flashes > MAX_FLASHES:
        return STATE_RETURNED, "flash_remains", "More than one residual flash remains"
    lower_band = baseline_density - tolerance
    upper_band = baseline_density + tolerance
    if low >= lower_band and high <= upper_band:
        return STATE_SIGNABLE, "pass", "Whole drift-corrected interval is within ±25 grid units"
    if high < lower_band or low > upper_band:
        return STATE_RETURNED, "control_drift", "Whole drift-corrected interval is outside ±25 grid units"
    return STATE_REREAD, "control_drift", "Drift-corrected interval crosses a ±25 grid-unit boundary"


def classify_proof(*, border_density: int, baseline_density: int, standard_nominal: int | None,
                   head_reading: int | None, tail_reading: int | None,
                   remaining_flashes: int = 0) -> dict[str, Any]:
    """Pure decision used by registration, batch review and tests."""
    if remaining_flashes > MAX_FLASHES:
        state, verdict, reason = classify_interval(baseline_density, (0, 0), remaining_flashes)
        return {"review_state": state, "verdict": verdict, "reason": reason, "interval": None}
    if None in (standard_nominal, head_reading, tail_reading):
        distance = abs(border_density - baseline_density)
        if distance <= TOLERANCE:
            return {"review_state": STATE_SIGNABLE, "verdict": "pass",
                    "reason": "Raw border density is within ±25 grid units", "interval": None,
                    "distance": distance}
        return {"review_state": STATE_RETURNED, "verdict": "control_drift",
                "reason": f"Border is {distance} grid units from the original baseline",
                "interval": None, "distance": distance}
    interval = drift_interval(border_density, standard_nominal, head_reading, tail_reading)
    state, verdict, reason = classify_interval(
        baseline_density, (interval["corrected_low"], interval["corrected_high"]), remaining_flashes)
    return {"review_state": state, "verdict": verdict, "reason": reason, "interval": interval}


def current_shift_key(now: datetime | None = None) -> str:
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return f"{moment.date().isoformat()}-DAY"


def shift_key_from_body(body: Any) -> str:
    explicit = as_text(getattr(body, "shift_key", None)) or as_text(pick_field(body, "shift_key"))
    if explicit:
        return explicit
    shift_date = as_text(getattr(body, "shift_date", None))
    shift_label = as_text(getattr(body, "shift_label", None))
    if shift_date and shift_label:
        return f"{shift_date}-{shift_label}"
    return current_shift_key()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_reel(conn, reel_code: str, calibration: dict[str, Any] | None = None) -> dict[str, Any]:
    calibration = calibration or {}
    row = conn.execute("SELECT * FROM film_reels WHERE code=%s FOR UPDATE", (reel_code,)).fetchone()
    if row is not None:
        return row
    return conn.execute(
        """INSERT INTO film_reels(code, standard_code, standard_nominal, head_reading, tail_reading,
                                  capacity, usage_note)
           VALUES (%s,%s,%s,%s,%s,1,%s) RETURNING *""",
        (reel_code, calibration.get("standard_code"), calibration.get("standard_nominal"),
         calibration.get("head_reading"), calibration.get("tail_reading"),
         calibration.get("usage_note")),
    ).fetchone()


def upsert_reel_calibration(conn, cal: dict[str, Any]) -> None:
    reel_code = cal.get("reel_code")
    if not reel_code:
        return
    conn.execute(
        """INSERT INTO film_reels(code, standard_code, standard_nominal, head_reading, tail_reading,
                                  usage_note)
           VALUES (%s,%s,%s,%s,%s,%s)
           ON CONFLICT (code) DO UPDATE SET
             standard_code=COALESCE(EXCLUDED.standard_code, film_reels.standard_code),
             standard_nominal=COALESCE(EXCLUDED.standard_nominal, film_reels.standard_nominal),
             head_reading=COALESCE(EXCLUDED.head_reading, film_reels.head_reading),
             tail_reading=COALESCE(EXCLUDED.tail_reading, film_reels.tail_reading),
             usage_note=COALESCE(EXCLUDED.usage_note, film_reels.usage_note),
             updated_at=now()""",
        (reel_code, cal.get("standard_code"), cal.get("standard_nominal"),
         cal.get("head_reading"), cal.get("tail_reading"), cal.get("usage_note")),
    )


def apply_proof_input(conn, proof: dict[str, Any], body: Any, actor: int) -> dict[str, Any]:
    """Persist voucher calibration and immediately make the deterministic call."""
    cal = extract_calibration(body)
    reel_code = cal["reel_code"] or proof.get("reel_code")
    if reel_code:
        cal["reel_code"] = reel_code
        upsert_reel_calibration(conn, cal)
    note = cal["usage_note"] or proof.get("usage_note")
    rank = cal["priority_rank"] or priority_rank(note)
    border = cal["border_density"] if cal["border_density"] is not None else proof["measured_density"]

    updated = conn.execute(
        """UPDATE retake_proofs SET
             reel_code=%s,
             frame_position=COALESCE(%s, frame_position),
             border_density=%s,
             standard_code=COALESCE(%s, standard_code),
             standard_nominal=COALESCE(%s, standard_nominal),
             head_reading=COALESCE(%s, head_reading),
             tail_reading=COALESCE(%s, tail_reading),
             usage_note=%s,
             priority_rank=%s
           WHERE code=%s AND scan_id=%s RETURNING *""",
        (reel_code, cal["frame_position"], border, cal["standard_code"],
         cal["standard_nominal"], cal["head_reading"], cal["tail_reading"],
         note, rank, proof["code"], proof["scan_id"]),
    ).fetchone()

    if reel_code and cal["standard_nominal"] is not None and cal["head_reading"] is not None \
            and cal["tail_reading"] is not None:
        control = conn.execute(
            "SELECT baseline_density FROM control_strips WHERE frame_code=%s AND code=%s",
            (updated["frame_code"], updated["control_code"]),
        ).fetchone()
        baseline = control["baseline_density"] if control else None
        if baseline is not None:
            decision = classify_proof(
                border_density=updated["border_density"], baseline_density=baseline,
                standard_nominal=updated["standard_nominal"], head_reading=updated["head_reading"],
                tail_reading=updated["tail_reading"], remaining_flashes=updated["remaining_flashes"])
            interval = decision.get("interval")
            conn.execute(
                """UPDATE retake_proofs SET review_state=%s, verdict=%s, review_reason=%s,
                      corrected_low=%s, corrected_high=%s, drift_low=%s, drift_high=%s,
                      reviewed_at=now()
                   WHERE code=%s AND scan_id=%s""",
                (decision["review_state"], decision["verdict"], decision["reason"],
                 interval["corrected_low"] if interval else None,
                 interval["corrected_high"] if interval else None,
                 interval["drift_low"] if interval else None,
                 interval["drift_high"] if interval else None,
                 proof["code"], proof["scan_id"]),
            )
            updated = conn.execute(
                "SELECT * FROM retake_proofs WHERE code=%s AND scan_id=%s",
                (proof["code"], proof["scan_id"])).fetchone()
    return updated


def review_reel(conn, reel_code: str) -> dict[str, Any]:
    """Review every voucher in a reel in one short SQL pass and return timing."""
    started = time.perf_counter()
    ensure_reel(conn, reel_code)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"reel-review:{reel_code}",))

    proofs = conn.execute(
        """SELECT p.*, c.baseline_density AS baseline_density
           FROM retake_proofs p
           JOIN control_strips c ON c.frame_code=p.frame_code AND c.code=p.control_code
           WHERE p.reel_code=%s
           ORDER BY p.frame_position NULLS LAST, p.recorded_at, p.code
           FOR UPDATE OF p""",
        (reel_code,),
    ).fetchall()

    counts = {STATE_SIGNABLE: 0, STATE_RETURNED: 0, STATE_REREAD: 0,
              STATE_REREAD_SIGNED: 0, STATE_REREAD_RETURNED: 0, STATE_RECORDED: 0}
    items = []
    for proof in proofs:
        decision = classify_proof(
            border_density=proof["border_density"] if proof.get("border_density") is not None
            else proof["measured_density"],
            baseline_density=proof["baseline_density"],
            standard_nominal=proof.get("standard_nominal"),
            head_reading=proof.get("head_reading"),
            tail_reading=proof.get("tail_reading"),
            remaining_flashes=proof["remaining_flashes"],
        )
        interval = decision.get("interval")
        state = decision["review_state"]
        counts[state] = counts.get(state, 0) + 1
        conn.execute(
            """UPDATE retake_proofs SET review_state=%s, verdict=%s, review_reason=%s,
                  corrected_low=%s, corrected_high=%s, drift_low=%s, drift_high=%s,
                  reviewed_at=now()
               WHERE code=%s AND scan_id=%s""",
            (state, decision["verdict"], decision["reason"],
             interval["corrected_low"] if interval else None,
             interval["corrected_high"] if interval else None,
             interval["drift_low"] if interval else None,
             interval["drift_high"] if interval else None,
             proof["code"], proof["scan_id"]),
        )
        item = dict(proof)
        item.update({
            "review_state": state,
            "verdict": decision["verdict"],
            "review_reason": decision["reason"],
            "corrected_low": interval["corrected_low"] if interval else None,
            "corrected_high": interval["corrected_high"] if interval else None,
        })
        items.append(item)

    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    summary = {"total": len(proofs), "decisions": counts, "elapsed_ms": elapsed_ms,
               "within_400ms": elapsed_ms < 400}
    conn.execute(
        """UPDATE film_reels SET last_reviewed_at=now(), last_review_ms=%s,
               last_summary=%s::jsonb, updated_at=now() WHERE code=%s""",
        (elapsed_ms, _jsonb(summary), reel_code),
    )
    return {**summary, "reel_code": reel_code, "elapsed_ms": elapsed_ms,
            "duration_ms": elapsed_ms, "threshold_ms": 400, "ok": elapsed_ms < 400,
            "counts": counts, "proofs": items}


def review_proof(conn, scan_id: int, proof_code: str) -> dict[str, Any]:
    """Re-evaluate one voucher from its stored light-box evidence."""
    proof = conn.execute(
        """SELECT p.*, c.baseline_density AS baseline_density
           FROM retake_proofs p JOIN control_strips c
             ON c.frame_code=p.frame_code AND c.code=p.control_code
           WHERE p.code=%s AND p.scan_id=%s FOR UPDATE OF p""",
        (proof_code, scan_id),
    ).fetchone()
    if proof is None:
        raise DomainError(404, "Retake proof voucher not found on this scan sheet")
    decision = classify_proof(
        border_density=proof["border_density"] if proof.get("border_density") is not None
        else proof["measured_density"],
        baseline_density=proof["baseline_density"],
        standard_nominal=proof.get("standard_nominal"),
        head_reading=proof.get("head_reading"), tail_reading=proof.get("tail_reading"),
        remaining_flashes=proof["remaining_flashes"])
    interval = decision.get("interval")
    updated = conn.execute(
        """UPDATE retake_proofs SET review_state=%s, verdict=%s, review_reason=%s,
              corrected_low=%s, corrected_high=%s, drift_low=%s, drift_high=%s, reviewed_at=now()
           WHERE code=%s AND scan_id=%s RETURNING *""",
        (decision["review_state"], decision["verdict"], decision["reason"],
         interval["corrected_low"] if interval else None,
         interval["corrected_high"] if interval else None,
         interval["drift_low"] if interval else None,
         interval["drift_high"] if interval else None,
         proof_code, scan_id),
    ).fetchone()
    return {"proof": updated, "review_state": decision["review_state"],
            "decision": _decision_name(decision["review_state"]), "reason": decision["reason"],
            "interval": interval}


def _decision_name(review_state: str) -> str:
    return {
        STATE_SIGNABLE: DECISION_SIGN,
        STATE_REREAD_SIGNED: DECISION_SIGN,
        STATE_RETURNED: DECISION_RETURN,
        STATE_REREAD_RETURNED: DECISION_RETURN,
        STATE_REREAD: DECISION_REREAD,
    }.get(review_state, review_state)


def _jsonb(value: Any) -> str:
    import json
    return json.dumps(value, ensure_ascii=False, default=str)


def get_reel(conn, reel_code: str) -> dict[str, Any]:
    reel = conn.execute("SELECT * FROM film_reels WHERE code=%s", (reel_code,)).fetchone()
    if reel is None:
        # A reel may exist only through voucher rows in a partially seeded DB.
        reel = ensure_reel(conn, reel_code)
    proofs = conn.execute(
        """SELECT p.*, c.baseline_density AS baseline_density
           FROM retake_proofs p
           LEFT JOIN control_strips c ON c.frame_code=p.frame_code AND c.code=p.control_code
           WHERE p.reel_code=%s
           ORDER BY p.frame_position NULLS LAST, p.recorded_at, p.code""",
        (reel_code,),
    ).fetchall()
    requests = conn.execute(
        "SELECT * FROM reread_requests WHERE reel_code=%s ORDER BY id", (reel_code,)).fetchall()
    requests_by_proof: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        requests_by_proof.setdefault(request["proof_code"], []).append(request)
    queue = []
    for proof in proofs:
        proof_requests = requests_by_proof.get(proof["code"], [])
        active = next((r for r in reversed(proof_requests)
                       if r["status"] in ("scheduled", "waiting")), proof_requests[-1] if proof_requests else None)
        if active is not None and active["status"] == "scheduled":
            queue_status = "scheduled"
        elif active is not None and active["status"] == "waiting":
            queue_status = "waiting"
        elif proof["review_state"] == STATE_REREAD:
            queue_status = "waiting"
        elif proof["review_state"] == STATE_REREAD_SIGNED:
            queue_status = "completed"
        else:
            queue_status = proof["review_state"]
        entry = {
            "scan_id": proof["scan_id"], "proof_code": proof["code"],
            "frame_position": proof["frame_position"], "usage_note": proof["usage_note"],
            "priority_rank": proof["priority_rank"], "review_state": proof["review_state"],
            "queue_status": queue_status, "reread_request": active,
        }
        queue.append(entry)
        proof["reread_requests"] = proof_requests
        proof["reread"] = active
        proof["queue_status"] = queue_status
        proof["decision"] = _decision_name(proof["review_state"])
    shifts = conn.execute(
        """SELECT s.*,
                  (SELECT count(*) FROM reread_requests r
                    WHERE r.shift_id=s.id AND r.occupies_slot) AS used_slots,
                  (SELECT count(*) FROM reread_requests r
                    WHERE r.shift_id=s.id AND r.status='waiting') AS waiting_count
           FROM reread_shifts s WHERE s.reel_code=%s ORDER BY s.id""",
        (reel_code,),
    ).fetchall()
    for shift in shifts:
        shift["remaining_slots"] = max(shift["capacity"] - shift["used_slots"], 0)
    counts = {STATE_SIGNABLE: 0, STATE_RETURNED: 0, STATE_REREAD: 0,
              STATE_REREAD_SIGNED: 0, STATE_REREAD_RETURNED: 0, STATE_RECORDED: 0}
    for proof in proofs:
        counts[proof["review_state"]] = counts.get(proof["review_state"], 0) + 1
    return {"reel": reel, "proof_count": len(proofs), "decisions": counts,
            "shifts": shifts, "queue": queue, "proofs": proofs}


def open_shift(conn, reel_code: str, shift_key: str, capacity: int, note: str | None = None) -> dict[str, Any]:
    ensure_reel(conn, reel_code)
    return conn.execute(
        """INSERT INTO reread_shifts(reel_code, shift_key, capacity, note)
           VALUES (%s,%s,%s,%s)
           ON CONFLICT (reel_code, shift_key)
           DO UPDATE SET capacity=EXCLUDED.capacity, note=COALESCE(EXCLUDED.note, reread_shifts.note),
                          updated_at=now()
           RETURNING *""",
        (reel_code, shift_key, capacity, note),
    ).fetchone()


def _lock_proof(conn, scan_id: int | None, proof_code: str) -> dict[str, Any]:
    if scan_id is None:
        proof = conn.execute("SELECT * FROM retake_proofs WHERE code=%s FOR UPDATE",
                             (proof_code,)).fetchone()
    else:
        proof = conn.execute(
            "SELECT * FROM retake_proofs WHERE code=%s AND scan_id=%s FOR UPDATE",
            (proof_code, scan_id)).fetchone()
    if proof is None:
        raise DomainError(404, "Retake proof voucher not found on this scan sheet")
    return proof


def _existing_request(conn, request_key: str | None, proof_code: str) -> dict[str, Any] | None:
    if request_key:
        row = conn.execute("SELECT * FROM reread_requests WHERE request_key=%s",
                           (request_key,)).fetchone()
        if row is not None:
            return row
    return conn.execute("SELECT * FROM reread_requests WHERE proof_code=%s",
                        (proof_code,)).fetchone()


def _ensure_shift_for_request(conn, proof: dict[str, Any], body: Any) -> dict[str, Any]:
    reel_code = proof.get("reel_code")
    if not reel_code:
        raise DomainError(409, "This voucher has no reel number; register reel calibration before reread")
    shift_key = shift_key_from_body(body)
    capacity = getattr(body, "capacity", None)
    if capacity is None:
        shift = conn.execute(
            "SELECT * FROM reread_shifts WHERE reel_code=%s AND shift_key=%s",
            (reel_code, shift_key)).fetchone()
        if shift is None:
            shift = open_shift(conn, reel_code, shift_key, 1)
        return shift
    return open_shift(conn, reel_code, shift_key, capacity)


def claim_reread(conn, scan_id: int | None, proof_code: str, body: Any, actor: int) -> tuple[dict[str, Any], bool]:
    """Reserve the last standard-lamp slot; losers remain visible as waiting."""
    proof = _lock_proof(conn, scan_id, proof_code)
    if proof["review_state"] in (STATE_SIGNABLE, STATE_REREAD_SIGNED):
        existing = _existing_request(conn, getattr(body, "request_key", None), proof_code)
        if existing is not None:
            return existing, False
        raise DomainError(409, "This voucher is already determinable or has a completed reread")
    if proof["review_state"] == STATE_RETURNED:
        raise DomainError(409, "This voucher was determined out of tolerance and must be returned")

    request_key = getattr(body, "request_key", None) or as_text(pick_field(body, "request_key"))
    if not request_key:
        raise DomainError(422, "request_key is required for idempotent reread claims")

    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 (f"reread:{proof['reel_code']}:{shift_key_from_body(body)}",))
    existing = _existing_request(conn, request_key, proof_code)
    if existing is not None:
        if existing["request_key"] != request_key:
            # Same sheet, a new retry key: the sheet's original placeholder is
            # still the canonical reservation.
            return existing, False
        return existing, False

    shift = _ensure_shift_for_request(conn, proof, body)
    used = conn.execute(
        "SELECT count(*) AS n FROM reread_requests WHERE shift_id=%s AND occupies_slot",
        (shift["id"],)).fetchone()["n"]
    if used >= shift["capacity"]:
        raise DomainError(409, "The standard-lamp shift has no remaining reread slot; the sheet stays waiting")

    note = as_text(getattr(body, "usage_note", None)) or as_text(getattr(body, "note", None)) or proof.get("usage_note")
    rank = priority_rank(note, getattr(body, "priority", None) or getattr(body, "urgency", None)
                          or proof.get("priority_rank"))
    position = used + 1
    try:
        request = conn.execute(
            """INSERT INTO reread_requests(shift_id,reel_code,scan_id,proof_code,request_key,
                   requested_by,mode,status,occupies_slot,priority_rank,usage_note,queue_position)
               VALUES (%s,%s,%s,%s,%s,%s,'claim','scheduled',true,%s,%s,%s) RETURNING *""",
            (shift["id"], proof["reel_code"], proof["scan_id"], proof["code"], request_key,
             actor, rank, note, position),
        ).fetchone()
    except UniqueViolation:
        existing = _existing_request(conn, request_key, proof_code)
        if existing is not None:
            return existing, False
        raise
    return request, True


def submit_reread_request(conn, scan_id: int | None, proof_code: str, body: Any,
                          actor: int) -> tuple[dict[str, Any], bool]:
    """Enqueue an application; both applicants get a visible queue record."""
    proof = _lock_proof(conn, scan_id, proof_code)
    request_key = getattr(body, "request_key", None) or as_text(pick_field(body, "request_key"))
    if not request_key:
        raise DomainError(422, "request_key is required for idempotent reread requests")

    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 (f"reread-queue:{proof.get('reel_code')}:{shift_key_from_body(body)}",))
    existing = _existing_request(conn, request_key, proof_code)
    if existing is not None:
        return existing, False

    if proof["review_state"] not in (STATE_REREAD, STATE_RECORDED) and proof["review_state"] is not None:
        # Completed/decided vouchers should not create another application.
        prior = conn.execute("SELECT * FROM reread_requests WHERE proof_code=%s ORDER BY id DESC LIMIT 1",
                             (proof_code,)).fetchone()
        if prior is not None:
            return prior, False

    shift = _ensure_shift_for_request(conn, proof, body)
    used = conn.execute(
        "SELECT count(*) AS n FROM reread_requests WHERE shift_id=%s AND occupies_slot",
        (shift["id"],)).fetchone()["n"]
    waiting = conn.execute(
        "SELECT count(*) AS n FROM reread_requests WHERE shift_id=%s AND status='waiting'",
        (shift["id"],)).fetchone()["n"]
    note = as_text(getattr(body, "usage_note", None)) or as_text(getattr(body, "note", None)) or proof.get("usage_note")
    rank = priority_rank(note, getattr(body, "priority", None) or getattr(body, "urgency", None)
                          or proof.get("priority_rank"))
    if used < shift["capacity"]:
        status, occupies, position = "scheduled", True, used + 1
    else:
        status, occupies, position = "waiting", False, waiting + 1
    try:
        request = conn.execute(
            """INSERT INTO reread_requests(shift_id,reel_code,scan_id,proof_code,request_key,
                   requested_by,mode,status,occupies_slot,priority_rank,usage_note,queue_position)
               VALUES (%s,%s,%s,%s,%s,%s,'enqueue',%s,%s,%s,%s,%s) RETURNING *""",
            (shift["id"], proof["reel_code"], proof["scan_id"], proof["code"], request_key,
             actor, status, occupies, rank, note, position),
        ).fetchone()
    except UniqueViolation:
        existing = _existing_request(conn, request_key, proof_code)
        if existing is not None:
            return existing, False
        raise
    return request, True


def resolve_reread(conn, request_id: int, body: Any, actor: int) -> dict[str, Any]:
    request = conn.execute("SELECT * FROM reread_requests WHERE id=%s FOR UPDATE",
                           (request_id,)).fetchone()
    if request is None:
        raise DomainError(404, "Reread request not found")
    return _resolve_request_row(conn, request, body, actor)


def resolve_proof_reread(conn, scan_id: int, proof_code: str, body: Any, actor: int) -> dict[str, Any]:
    _lock_proof(conn, scan_id, proof_code)
    request = conn.execute(
        "SELECT * FROM reread_requests WHERE proof_code=%s ORDER BY id DESC LIMIT 1 FOR UPDATE",
        (proof_code,)).fetchone()
    if request is None:
        raise DomainError(409, "No standard-lamp slot has been reserved for this voucher")
    return _resolve_request_row(conn, request, body, actor)


def _resolve_request_row(conn, request: dict[str, Any], body: Any, actor: int) -> dict[str, Any]:
    if request["status"] == "completed":
        proof = conn.execute("SELECT * FROM retake_proofs WHERE code=%s AND scan_id=%s",
                             (request["proof_code"], request["scan_id"])).fetchone()
        return {"created": False, "replayed": True, "request": request, "proof": proof}
    if request["status"] != "scheduled" or not request["occupies_slot"]:
        raise DomainError(409, "A waiting reread request cannot be resolved before it receives the current slot")

    actual = None
    for field in ("actual_density", "reading", "density", "measured_density", "border_density"):
        value = getattr(body, field, None)
        if value is not None:
            actual = as_int(value)
            break
    if actual is None:
        actual = as_int(pick_field(body, "actual_density")) or as_int(pick_field(body, "reading"))
    if actual is None or not 0 <= actual <= 1000:
        raise DomainError(422, "A valid actual standard-lamp density reading is required")

    proof = conn.execute("SELECT * FROM retake_proofs WHERE code=%s AND scan_id=%s FOR UPDATE",
                         (request["proof_code"], request["scan_id"])).fetchone()
    if proof is None:
        raise DomainError(404, "Retake proof referenced by reread request is missing")
    control = conn.execute(
        "SELECT baseline_density FROM control_strips WHERE frame_code=%s AND code=%s",
        (proof["frame_code"], proof["control_code"])).fetchone()
    baseline = control["baseline_density"] if control else None
    if baseline is None:
        raise DomainError(409, "Original border baseline is missing; cannot verify reread")

    passed = proof["remaining_flashes"] <= MAX_FLASHES and abs(actual - baseline) <= TOLERANCE
    state = STATE_REREAD_SIGNED if passed else STATE_REREAD_RETURNED
    verdict = "pass" if passed else "control_drift"
    reason = (f"Standard-lamp reread {actual} is within ±25 of baseline {baseline}"
              if passed else
              f"Standard-lamp reread {actual} is {abs(actual - baseline)} units from baseline {baseline}")
    updated_proof = conn.execute(
        """UPDATE retake_proofs SET review_state=%s, verdict=%s, review_reason=%s,
               reread_reading=%s, reread_at=now(), reviewed_at=now(),
               review_signed_by=%s, review_signed_at=now()
           WHERE code=%s AND scan_id=%s RETURNING *""",
        (state, verdict, reason, actual, actor, proof["code"], proof["scan_id"]),
    ).fetchone()
    updated_request = conn.execute(
        """UPDATE reread_requests SET status='completed', resolved_at=now(),
               actual_density=%s, decision=%s, updated_at=now() WHERE id=%s RETURNING *""",
        (actual, DECISION_SIGN if passed else DECISION_RETURN, request["id"]),
    ).fetchone()
    return {"created": True, "replayed": False, "decision": updated_request["decision"],
            "request": updated_request, "proof": updated_proof}


def candidates(conn, reel_code: str, shift_key: str | None = None) -> dict[str, Any]:
    """Critical vouchers still waiting for a standard-lamp decision."""
    reel = ensure_reel(conn, reel_code)
    shift = None
    if shift_key:
        shift = conn.execute("SELECT * FROM reread_shifts WHERE reel_code=%s AND shift_key=%s",
                             (reel_code, shift_key)).fetchone()
    rows = conn.execute(
        """SELECT p.*,
                  (SELECT r.status FROM reread_requests r
                    WHERE r.proof_code=p.code ORDER BY id DESC LIMIT 1) AS request_status,
                  (SELECT r.id FROM reread_requests r
                    WHERE r.proof_code=p.code AND r.status='scheduled' LIMIT 1) AS grant_id
           FROM retake_proofs p
           WHERE p.reel_code=%s AND p.review_state IN (%s,%s)
           ORDER BY p.priority_rank DESC, p.frame_position NULLS LAST, p.code""",
        (reel_code, STATE_REREAD, STATE_RECORDED),
    ).fetchall()
    waiting = []
    scheduled = []
    for row in rows:
        item = dict(row)
        if row["grant_id"] is not None:
            item["queue_status"] = "scheduled"
            scheduled.append(item)
        else:
            item["queue_status"] = "waiting"
            waiting.append(item)
    return {"reel": reel, "shift": shift, "scheduled": scheduled, "waiting": waiting,
            "candidates": waiting + scheduled}
