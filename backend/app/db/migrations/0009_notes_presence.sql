-- Free notes on projects and sites (editors write them), and when each account was last seen
-- (the people list: who is online, who was here when).
ALTER TABLE projects ADD COLUMN note TEXT;
ALTER TABLE sites ADD COLUMN note TEXT;
ALTER TABLE users ADD COLUMN last_seen_at TEXT;
