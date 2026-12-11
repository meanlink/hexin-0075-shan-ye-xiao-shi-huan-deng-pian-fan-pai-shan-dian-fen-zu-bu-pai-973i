def seed(conn):
    conn.execute("INSERT INTO slide_sleeves(code,shelf) VALUES ('SLEEVE-13','柜二层盒五') ON CONFLICT DO NOTHING")
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO slide_frames(code,sleeve_code,title) VALUES (%s,'SLEEVE-13',%s) ON CONFLICT DO NOTHING",
            [("FRAME-ORCHARD","校园果园剪影片"),("FRAME-ARCH","礼堂拱门剪影片")],
        )
        cursor.executemany(
            "INSERT INTO control_strips(frame_code,code,x_left,x_right,baseline_density) VALUES (%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            [("FRAME-ORCHARD","CTL-CROSS",17,31,705),("FRAME-ORCHARD","CTL-BORDER",2,12,710),
             ("FRAME-ARCH","CTL-BORDER",1,12,700)],
        )
