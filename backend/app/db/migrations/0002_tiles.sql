CREATE TABLE tiles (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    point_count INTEGER NOT NULL,
    min_x REAL NOT NULL,
    min_y REAL NOT NULL,
    min_z REAL NOT NULL,
    max_x REAL NOT NULL,
    max_y REAL NOT NULL,
    max_z REAL NOT NULL,
    crs TEXT NOT NULL,
    footprint_wgs84 TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    crs_matches_project INTEGER NOT NULL,
    overlaps TEXT NOT NULL DEFAULT '[]',
    survey_key TEXT NOT NULL,
    layer_id TEXT NOT NULL,
    layer_label TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- `overlaps` is a JSON array of {id, fraction}; the layer columns are derived
-- again by the application whenever a tile is added or removed.
CREATE INDEX tiles_project_id ON tiles (project_id);
CREATE UNIQUE INDEX tiles_project_file ON tiles (project_id, filename, size_bytes);
