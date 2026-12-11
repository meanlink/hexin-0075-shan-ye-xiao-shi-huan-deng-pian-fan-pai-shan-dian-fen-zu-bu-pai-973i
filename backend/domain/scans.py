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
    row["proofs"]=conn.execute("SELECT * FROM retake_proofs WHERE scan_id=%s ORDER BY code LIMIT 30",(item,)).fetchall()
    row["archive"]=conn.execute("SELECT * FROM archive_retake_cards WHERE scan_id=%s",(item,)).fetchone()
    return row
