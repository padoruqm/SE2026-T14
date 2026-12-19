-- Clearer audit actions (the log names a route explicitly since this version).
UPDATE audit_log SET action = 'export site'
    WHERE action = 'create site' AND status = 202 AND target_type = 'site';
UPDATE audit_log SET action = 'upload tile', target_type = 'tile', target_id = NULL, target_name = NULL
    WHERE action = 'create tile in project';
UPDATE audit_log SET action = 'create site', target_type = 'site', target_id = NULL, target_name = NULL
    WHERE action = 'create site in project';
UPDATE audit_log SET action = 'create annotation', target_type = 'annotation', target_id = NULL,
    target_name = NULL
    WHERE action = 'create annotation in project';
UPDATE audit_log SET action = 'take the lock of project' WHERE action = 'take lock on project';
UPDATE audit_log SET action = 'release the lock of project' WHERE action = 'release lock on project';
UPDATE audit_log SET action = 'reorder projects' WHERE action = 'reorder';
UPDATE audit_log SET action = 'end the sessions of user' WHERE action = 'end sessions of user';
