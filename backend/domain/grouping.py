from hashlib import sha256
import json

from domain import scans, spectral


def map_regions(conn,item):
    row=scans.scan(conn,item,lock=True)
    if row["status"]!="queued":
        return {"state":row["status"],"processed":False}
    points=scans.points(conn,item)
    try:
        labels,separation,stability=spectral.fit(points)
    except ValueError as error:
        conn.execute("UPDATE contact_scans SET status='unstable' WHERE id=%s",(item,))
        return {"state":"unstable","reason":str(error)}
    groups={}
    for point,group in zip(points,labels,strict=True):
        groups.setdefault(group,[]).append(point)
    output=[]
    for group, members in sorted(groups.items()):
        x=[p["x"] for p in members]
        y=[p["y"] for p in members]
        output.append({"region":group,"count":len(members),"bounds":[min(x),max(x),min(y),max(y)]})
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO flash_clusters(scan_id,cluster_no,point_count,x_min,x_max,y_min,y_max) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            [(item,g["region"],g["count"],*g["bounds"]) for g in output],
        )
        cursor.executemany("INSERT INTO flash_assignments(scan_id,position,cluster_no) VALUES (%s,%s,%s)",
                           [(item,p["position"],label) for p,label in zip(points,labels,strict=True)])
    state="mapped" if separation>=0.35 and stability>=0.75 else "unstable"
    digest=sha256(json.dumps(points,sort_keys=True).encode()).hexdigest()
    conn.execute("UPDATE contact_scans SET status=%s,fit_stability=%s,fit_digest=%s WHERE id=%s",
                 (state,stability,digest,item))
    return {"state":state,"method":"RBF spectral clustering and perturbed rerun","groups":output,
            "stability":round(stability,6),"silhouette":round(separation,6),"digest":digest}
