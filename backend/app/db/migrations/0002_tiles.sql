CREATE TABLE tiles (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    point_count INTEGER NOT NULL CHECK (point_count >= 0),
    crs TEXT NOT NULL,
    min_x REAL NOT NULL,
    min_y REAL NOT NULL,
    min_z REAL NOT NULL,
    max_x REAL NOT NULL,
    max_y REAL NOT NULL,
    max_z REAL NOT NULL,
    year INTEGER,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX tiles_project_filename ON tiles (project_id, filename COLLATE NOCASE);
CREATE INDEX tiles_project_id ON tiles (project_id, created_at, id);
