from core.errors import DomainError


def scan(conn,item,*,lock=False):
    sql="SELECT * FROM contact_scans WHERE id=%s"
    if lock:
        sql+=" FOR UPDATE"
    row=conn.execute(sql,(item,)).fetchone()
    if row is None:
        raise DomainError(404,"Slide contact scan not found")
    return row


def points(conn,item):
    return conn.execute("SELECT position,x,y,gap_ms,dwell_ms FROM flash_points WHERE scan_id=%s ORDER BY position",
                        (item,)).fetchall()


def detail(conn,item):
    row=scan(conn,item)
    row["clusters"]=conn.execute("SELECT * FROM flash_clusters WHERE scan_id=%s ORDER BY cluster_no",(item,)).fetchall()
    proofs=conn.execute("SELECT * FROM retake_proofs WHERE scan_id=%s ORDER BY code LIMIT 30",(item,)).fetchall()
    requests=conn.execute("SELECT * FROM reread_requests WHERE scan_id=%s ORDER BY id",(item,)).fetchall()
    requests_by_proof={}
    for request in requests:
        requests_by_proof.setdefault(request["proof_code"],[]).append(request)
    for proof in proofs:
        proof_requests=requests_by_proof.get(proof["code"],[])
        proof["reread_requests"]=proof_requests
        active=next((request for request in reversed(proof_requests)
                     if request["status"] in ("scheduled","waiting")),
                    proof_requests[-1] if proof_requests else None)
        proof["reread"]=active
        if active is not None and active["status"] in ("scheduled","waiting","completed"):
            proof["queue_status"]=active["status"]
        elif proof.get("review_state")=="reread_required":
            proof["queue_status"]="waiting"
        else:
            proof["queue_status"]=proof.get("review_state","recorded")
    row["proofs"]=proofs
    row["reread_queue"]=requests
    row["archive"]=conn.execute("SELECT * FROM archive_retake_cards WHERE scan_id=%s",(item,)).fetchone()
    return row
