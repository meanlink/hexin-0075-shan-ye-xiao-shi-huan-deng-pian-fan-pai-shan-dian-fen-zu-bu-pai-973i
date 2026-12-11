CREATE TABLE flash_clusters (
    scan_id bigint NOT NULL REFERENCES contact_scans,
    cluster_no integer NOT NULL CHECK (cluster_no BETWEEN 1 AND 4),
    point_count integer NOT NULL CHECK (point_count >= 1),
    x_min integer NOT NULL,
    x_max integer NOT NULL CHECK (x_max >= x_min),
    y_min integer NOT NULL,
    y_max integer NOT NULL CHECK (y_max >= y_min),
    PRIMARY KEY (scan_id,cluster_no)
);
CREATE TABLE flash_assignments (
    scan_id bigint NOT NULL,
    position integer NOT NULL,
    cluster_no integer NOT NULL,
    PRIMARY KEY (scan_id,position),
    FOREIGN KEY (scan_id,position) REFERENCES flash_points,
    FOREIGN KEY (scan_id,cluster_no) REFERENCES flash_clusters
);
