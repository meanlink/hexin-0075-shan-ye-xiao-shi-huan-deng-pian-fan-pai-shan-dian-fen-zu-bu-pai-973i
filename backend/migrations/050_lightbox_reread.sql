-- Light-box replacement calibration and standard-lamp reread queue.
--
-- A replacement light box adds the same additive reading shift to the
-- accompanying standard strip and the same-frame border strip.  The reel's
-- head/tail standard readings bound the in-reel lamp variation, so a border
-- reading is corrected to an interval rather than one over-confident value.
-- Proofs whose interval crosses the ±25 grid-unit acceptance boundary remain
-- uncertain and must be resolved by a standard-lamp reread.

CREATE TABLE film_reels (
    code text PRIMARY KEY,
    standard_code text,
    standard_nominal integer CHECK (standard_nominal IS NULL OR standard_nominal BETWEEN 0 AND 1000),
    head_reading integer CHECK (head_reading IS NULL OR head_reading BETWEEN 0 AND 1000),
    tail_reading integer CHECK (tail_reading IS NULL OR tail_reading BETWEEN 0 AND 1000),
    capacity integer NOT NULL DEFAULT 1 CHECK (capacity BETWEEN 0 AND 100),
    shift_key text,
    usage_note text,
    last_reviewed_at timestamptz,
    last_review_ms double precision,
    last_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE retake_proofs
    ADD COLUMN reel_code text REFERENCES film_reels(code),
    ADD COLUMN frame_position integer CHECK (frame_position IS NULL OR frame_position BETWEEN 1 AND 9999),
    ADD COLUMN border_density integer CHECK (border_density IS NULL OR border_density BETWEEN 0 AND 1000),
    ADD COLUMN standard_code text,
    ADD COLUMN standard_nominal integer CHECK (standard_nominal IS NULL OR standard_nominal BETWEEN 0 AND 1000),
    ADD COLUMN head_reading integer CHECK (head_reading IS NULL OR head_reading BETWEEN 0 AND 1000),
    ADD COLUMN tail_reading integer CHECK (tail_reading IS NULL OR tail_reading BETWEEN 0 AND 1000),
    ADD COLUMN usage_note text,
    ADD COLUMN priority_rank integer NOT NULL DEFAULT 0,
    ADD COLUMN review_state text NOT NULL DEFAULT 'recorded'
        CHECK (review_state IN (
            'recorded', 'signable', 'returned', 'reread_required',
            'reread_signed', 'reread_returned'
        )),
    ADD COLUMN corrected_low integer,
    ADD COLUMN corrected_high integer,
    ADD COLUMN drift_low integer,
    ADD COLUMN drift_high integer,
    ADD COLUMN review_reason text,
    ADD COLUMN reviewed_at timestamptz,
    ADD COLUMN reread_reading integer CHECK (reread_reading IS NULL OR reread_reading BETWEEN 0 AND 1000),
    ADD COLUMN reread_at timestamptz,
    ADD COLUMN review_signed_by bigint REFERENCES users(id),
    ADD COLUMN review_signed_at timestamptz;

CREATE INDEX retake_proofs_reel_order_idx
    ON retake_proofs(reel_code, frame_position, recorded_at, code);
CREATE INDEX retake_proofs_review_state_idx
    ON retake_proofs(reel_code, review_state);

CREATE TABLE reread_shifts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reel_code text NOT NULL REFERENCES film_reels(code),
    shift_key text NOT NULL,
    capacity integer NOT NULL DEFAULT 1 CHECK (capacity BETWEEN 0 AND 100),
    note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (reel_code, shift_key)
);

CREATE TABLE reread_requests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shift_id bigint NOT NULL REFERENCES reread_shifts(id),
    reel_code text NOT NULL REFERENCES film_reels(code),
    scan_id bigint NOT NULL REFERENCES contact_scans(id),
    proof_code text NOT NULL,
    request_key text NOT NULL UNIQUE,
    requested_by bigint NOT NULL REFERENCES users(id),
    mode text NOT NULL DEFAULT 'claim' CHECK (mode IN ('claim', 'enqueue')),
    status text NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'scheduled', 'completed', 'cancelled')),
    occupies_slot boolean NOT NULL DEFAULT false,
    priority_rank integer NOT NULL DEFAULT 0,
    usage_note text,
    queue_position integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    actual_density integer CHECK (actual_density IS NULL OR actual_density BETWEEN 0 AND 1000),
    decision text CHECK (decision IS NULL OR decision IN ('sign', 'return')),
    UNIQUE (proof_code),
    FOREIGN KEY (proof_code, scan_id) REFERENCES retake_proofs(code, scan_id)
);

CREATE INDEX reread_requests_shift_queue_idx
    ON reread_requests(shift_id, status, priority_rank DESC, id);
CREATE INDEX reread_requests_scan_idx
    ON reread_requests(scan_id);
CREATE INDEX reread_requests_reel_idx
    ON reread_requests(reel_code, status);
