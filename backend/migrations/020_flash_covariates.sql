CREATE TABLE contact_scans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL UNIQUE,
    frame_code text NOT NULL REFERENCES slide_frames,
    started_by bigint NOT NULL REFERENCES users,
    job_id bigint UNIQUE REFERENCES jobs,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','mapped','unstable','archived')),
    fit_stability double precision CHECK (fit_stability BETWEEN -1 AND 1),
    fit_digest text,
    selected_cluster integer,
    UNIQUE (id,frame_code)
);
CREATE TABLE flash_points (
    scan_id bigint NOT NULL REFERENCES contact_scans,
    position integer NOT NULL CHECK (position BETWEEN 1 AND 80),
    x integer NOT NULL CHECK (x BETWEEN 0 AND 100),
    y integer NOT NULL CHECK (y BETWEEN 0 AND 100),
    gap_ms integer NOT NULL CHECK (gap_ms BETWEEN 1 AND 1000),
    dwell_ms integer NOT NULL CHECK (dwell_ms BETWEEN 1 AND 400),
    PRIMARY KEY (scan_id,position)
);
