-- Administration. An admin is an editor with is_admin set (the API shows the role "admin");
-- a disabled account cannot sign in. A session may act as another user (an admin's
-- impersonation): acting_as is that user. The audit log keeps every change: who did it, and
-- for whom when acting as someone else.
ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sessions ADD COLUMN acting_as TEXT REFERENCES users (id) ON DELETE SET NULL;

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT,
    acting_as TEXT,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    target_name TEXT,
    project_id TEXT,
    status INTEGER NOT NULL,
    detail TEXT
);

CREATE INDEX audit_log_at ON audit_log (at);
