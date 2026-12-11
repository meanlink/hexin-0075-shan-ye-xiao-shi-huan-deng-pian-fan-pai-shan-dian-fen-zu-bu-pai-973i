CREATE TABLE slide_sleeves (
    code text PRIMARY KEY,
    shelf text NOT NULL
);
CREATE TABLE slide_frames (
    code text PRIMARY KEY,
    sleeve_code text NOT NULL REFERENCES slide_sleeves,
    title text NOT NULL
);
CREATE TABLE control_strips (
    frame_code text NOT NULL REFERENCES slide_frames,
    code text NOT NULL,
    x_left integer NOT NULL CHECK (x_left BETWEEN 0 AND 99),
    x_right integer NOT NULL CHECK (x_right BETWEEN 1 AND 100 AND x_right>x_left),
    baseline_density integer NOT NULL CHECK (baseline_density BETWEEN 0 AND 1000),
    PRIMARY KEY (frame_code,code)
);
