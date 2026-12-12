-- How a project shows on the shared map: its colour (#rrggbb, NULL for the
-- palette default) and its place in the projects list (NULL sorts last).
ALTER TABLE projects ADD COLUMN color TEXT;
ALTER TABLE projects ADD COLUMN sort_order INTEGER;
