CREATE TABLE sites (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    layer_id TEXT NOT NULL,
    name TEXT NOT NULL,
    crs TEXT NOT NULL,
    polygon_wgs84 TEXT NOT NULL,
    polygon_crs TEXT NOT NULL,
    recipe TEXT NOT NULL,
    dataset_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('empty', 'building', 'ready', 'stale', 'failed')),
    error TEXT,
    point_count INTEGER,
    bounds TEXT,
    tile_ids TEXT NOT NULL DEFAULT '[]',
    created_by TEXT NOT NULL REFERENCES users (id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Polygons are JSON rings of [lon, lat] (WGS84) and [x, y] (the site CRS, the
-- CRS of its layer); `recipe` is SPEC section 5; `bounds` and `tile_ids` describe
-- the current dataset (the last successful build).
CREATE INDEX sites_project_id ON sites (project_id);
CREATE UNIQUE INDEX sites_project_name ON sites (project_id, name COLLATE NOCASE);
