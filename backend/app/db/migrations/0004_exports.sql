-- No foreign keys to projects or sites: an export is a snapshot that outlives
-- both, so it keeps their ids and names as plain values.
CREATE TABLE exports (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    project_name TEXT NOT NULL,
    site_id TEXT NOT NULL,
    site_name TEXT NOT NULL,
    filename TEXT NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('las', 'laz')),
    size_bytes INTEGER NOT NULL,
    point_count INTEGER NOT NULL,
    bounds TEXT NOT NULL,
    crs TEXT,
    classes_kept TEXT,
    recipe_snapshot TEXT NOT NULL,
    note TEXT,
    hidden INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL REFERENCES users (id),
    created_at TEXT NOT NULL
);

CREATE INDEX exports_project_id ON exports (project_id);
CREATE INDEX exports_site_id ON exports (site_id);
