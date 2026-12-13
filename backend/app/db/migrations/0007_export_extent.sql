-- The site's extent and survey layer at export time. An export outlives its
-- site and project, so the map of an export reads these, not the site.
-- polygon_wgs84 and polygon_crs are closed JSON rings ([lon, lat] and [x, y]
-- in the site CRS). extent_source is 'export' when written by the export job
-- and 'site' when filled below from a site that still existed when this
-- migration ran (its polygon could have changed after the export); NULL when
-- the site was already gone.
ALTER TABLE exports ADD COLUMN polygon_wgs84 TEXT;
ALTER TABLE exports ADD COLUMN polygon_crs TEXT;
ALTER TABLE exports ADD COLUMN layer_id TEXT;
ALTER TABLE exports ADD COLUMN layer_label TEXT;
ALTER TABLE exports ADD COLUMN extent_source TEXT CHECK (extent_source IN ('export', 'site'));

UPDATE exports
SET polygon_wgs84 = (SELECT s.polygon_wgs84 FROM sites s WHERE s.id = exports.site_id),
    polygon_crs = (SELECT s.polygon_crs FROM sites s WHERE s.id = exports.site_id),
    layer_id = (SELECT s.layer_id FROM sites s WHERE s.id = exports.site_id),
    extent_source = 'site'
WHERE EXISTS (SELECT 1 FROM sites s WHERE s.id = exports.site_id);

-- The label of the layer: a tile still in it, else a tile the site was built from.
UPDATE exports
SET layer_label = COALESCE(
    (SELECT t.layer_label FROM tiles t
     WHERE t.project_id = exports.project_id AND t.layer_id = exports.layer_id
     ORDER BY t.created_at, t.rowid LIMIT 1),
    (SELECT t.layer_label FROM sites s, json_each(s.tile_ids) j
     JOIN tiles t ON t.id = j.value
     WHERE s.id = exports.site_id
     ORDER BY t.created_at, t.rowid LIMIT 1)
)
WHERE extent_source = 'site';
