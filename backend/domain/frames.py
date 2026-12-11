from core.errors import DomainError


def frame(conn,code):
    row=conn.execute("SELECT f.*,s.shelf FROM slide_frames f JOIN slide_sleeves s ON s.code=f.sleeve_code "
                     "WHERE f.code=%s",(code,)).fetchone()
    if row is None:
        raise DomainError(404,"School archive slide frame not found")
    row["controls"]=conn.execute("SELECT * FROM control_strips WHERE frame_code=%s ORDER BY code",(code,)).fetchall()
    return row
