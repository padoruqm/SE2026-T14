CREATE TABLE annotations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    site_id TEXT,
    x REAL NOT NULL,
    y REAL NOT NULL,
    z REAL,
    crs TEXT NOT NULL,
    lon REAL NOT NULL,
    lat REAL NOT NULL,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    attributes TEXT NOT NULL DEFAULT '{}',
    created_by TEXT NOT NULL REFERENCES users (id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- `crs` is the CRS of x/y/z; lon/lat are WGS84. Both pairs are always stored.
-- `site_id` has no foreign key yet: the sites table comes with migration 0003
-- on another branch (see `check_site` in app/services/annotations.py).
-- `attributes` is a JSON object of string keys to string/number/bool/null.
CREATE INDEX annotations_project_id ON annotations (project_id, created_at);
