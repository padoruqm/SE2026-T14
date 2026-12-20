-- One admin account: the database refuses a second one.
CREATE UNIQUE INDEX users_one_admin ON users (is_admin) WHERE is_admin = 1;
