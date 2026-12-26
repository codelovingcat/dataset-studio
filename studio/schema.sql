CREATE TABLE IF NOT EXISTS members (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, login TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('owner','contributor','reviewer','engineer')),
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
  token TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('contributor','reviewer','engineer')),
  expires_at BIGINT NOT NULL, issued_by TEXT NOT NULL REFERENCES members(id)
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, member_id TEXT NOT NULL REFERENCES members(id), expires_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
  author TEXT NOT NULL REFERENCES members(id), created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
  payload TEXT NOT NULL, summary TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
  name TEXT NOT NULL, digest TEXT NOT NULL, content BYTEA NOT NULL,
  uploaded_by TEXT NOT NULL REFERENCES members(id), created_at TEXT NOT NULL,
  UNIQUE(dataset_id,digest)
);
CREATE TABLE IF NOT EXISTS releases (
  id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
  version INTEGER NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL,
  digest TEXT NOT NULL, details TEXT NOT NULL, content BYTEA NOT NULL,
  published_by TEXT NOT NULL REFERENCES members(id),
  UNIQUE(dataset_id,version), UNIQUE(dataset_id,revision)
);
CREATE TABLE IF NOT EXISTS experiments (
  id TEXT PRIMARY KEY, release_id TEXT NOT NULL REFERENCES releases(id),
  member_id TEXT NOT NULL REFERENCES members(id), created_at TEXT NOT NULL,
  model TEXT NOT NULL, platform TEXT NOT NULL, strategy TEXT NOT NULL,
  checkpoint TEXT NOT NULL, metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY, member_id TEXT NOT NULL REFERENCES members(id),
  dataset_id TEXT REFERENCES datasets(id), happened TEXT NOT NULL,
  action TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_time ON audit_events(happened);
CREATE INDEX IF NOT EXISTS sources_by_digest ON sources(digest);
CREATE INDEX IF NOT EXISTS sources_by_dataset ON sources(dataset_id);
CREATE INDEX IF NOT EXISTS sessions_by_member ON sessions(member_id);
CREATE INDEX IF NOT EXISTS experiments_by_release ON experiments(release_id);
