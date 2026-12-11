from core.jobs import enqueue
from domain import frames
from domain.contracts import ScanIn


def register(conn,body: ScanIn,actor):
    frames.frame(conn,body.frame_code)
    item=conn.execute("INSERT INTO contact_scans(code,frame_code,started_by) VALUES (%s,%s,%s) RETURNING id",
                      (body.code,body.frame_code,actor)).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO flash_points(scan_id,position,x,y,gap_ms,dwell_ms) VALUES (%s,%s,%s,%s,%s,%s)",
                           [(item["id"],pos,p.x,p.y,p.gap_ms,p.dwell_ms) for pos,p in enumerate(body.points,1)])
    job=enqueue(conn,"map_projection_flashes",{"scan_id":item["id"]})
    conn.execute("UPDATE contact_scans SET job_id=%s WHERE id=%s",(job["id"],item["id"]))
    return {"scan_id":item["id"],"job_id":job["id"]}
