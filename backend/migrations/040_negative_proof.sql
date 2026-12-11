CREATE TABLE retake_proofs (
    code text PRIMARY KEY,
    scan_id bigint NOT NULL,
    frame_code text NOT NULL,
    cluster_no integer NOT NULL,
    control_code text NOT NULL,
    measured_density integer NOT NULL CHECK (measured_density BETWEEN 0 AND 1000),
    remaining_flashes integer NOT NULL CHECK (remaining_flashes BETWEEN 0 AND 30),
    verdict text NOT NULL CHECK (verdict IN ('pass','control_drift','flash_remains')),
    recorder bigint NOT NULL REFERENCES users,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (scan_id,frame_code) REFERENCES contact_scans(id,frame_code),
    FOREIGN KEY (scan_id,cluster_no) REFERENCES flash_clusters,
    FOREIGN KEY (frame_code,control_code) REFERENCES control_strips,
    UNIQUE (code,scan_id)
);
CREATE TABLE archive_retake_cards (
    scan_id bigint PRIMARY KEY REFERENCES contact_scans,
    proof_code text NOT NULL,
    signed_by bigint NOT NULL REFERENCES users,
    archive_label text NOT NULL UNIQUE,
    signed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (proof_code,scan_id) REFERENCES retake_proofs(code,scan_id)
);
