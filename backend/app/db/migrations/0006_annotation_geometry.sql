-- Measurement annotations: a polyline or a polygon besides the point.
-- `geometry` is a JSON list of [x, y, z|null] vertices in `crs` (a polygon ring
-- is stored open, without the closing vertex); `geometry_wgs84` the same
-- vertices as [lon, lat]; `measurements` the lengths, area and perimeter
-- computed in `crs` when it was written. All three are null for points, whose
-- position stays in x/y/z/lon/lat. For lines and polygons x/y/z/lon/lat hold
-- the first vertex, so lists, popups and the CSV columns still have a place.
ALTER TABLE annotations ADD COLUMN kind TEXT NOT NULL DEFAULT 'point'
    CHECK (kind IN ('point', 'line', 'polygon'));
ALTER TABLE annotations ADD COLUMN geometry TEXT;
ALTER TABLE annotations ADD COLUMN geometry_wgs84 TEXT;
ALTER TABLE annotations ADD COLUMN measurements TEXT;
