BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('simulation','manual')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','paused','closed')),
    limits TEXT NOT NULL,
    preferences TEXT NOT NULL,
    policy_revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dealers (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(case_id, id)
);

CREATE TABLE IF NOT EXISTS vehicles (
    case_id INTEGER NOT NULL REFERENCES cases ON DELETE CASCADE,
    vehicle_id TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(case_id, vehicle_id)
);

CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases ON DELETE CASCADE,
    dealer_id INTEGER NOT NULL,
    vehicle_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('lease','purchase')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(case_id, dealer_id, vehicle_id, kind),
    FOREIGN KEY(case_id, dealer_id) REFERENCES dealers(case_id,id) ON DELETE CASCADE,
    FOREIGN KEY(case_id, vehicle_id) REFERENCES vehicles ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER NOT NULL REFERENCES threads ON DELETE CASCADE,
    origin TEXT NOT NULL CHECK (origin IN ('manual','simulation')),
    author TEXT NOT NULL CHECK (author IN ('buyer','dealer')),
    body TEXT NOT NULL,
    pending INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(thread_id,id)
);

CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER NOT NULL REFERENCES threads ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version > 0),
    source_message INTEGER,
    sources TEXT NOT NULL,
    payload TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(thread_id, version),
    UNIQUE(thread_id, source_message),
    FOREIGN KEY(thread_id,source_message) REFERENCES messages(thread_id,id) ON DELETE CASCADE
);

CREATE TRIGGER IF NOT EXISTS immutable_quote BEFORE UPDATE ON quotes
BEGIN SELECT RAISE(ABORT, 'Append a quote revision instead'); END;

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL REFERENCES quotes ON DELETE CASCADE,
    source TEXT NOT NULL,
    facts TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL REFERENCES quotes ON DELETE CASCADE,
    last_message INTEGER NOT NULL,
    policy_revision INTEGER NOT NULL,
    action TEXT NOT NULL,
    explanation TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS decision_evidence (
    decision_id INTEGER NOT NULL REFERENCES decisions ON DELETE CASCADE,
    evidence_id INTEGER NOT NULL REFERENCES evidence ON DELETE CASCADE,
    PRIMARY KEY(decision_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id INTEGER NOT NULL REFERENCES decisions ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(decision_id, revision)
);

CREATE TABLE IF NOT EXISTS approvals (
    draft_id INTEGER PRIMARY KEY REFERENCES drafts ON DELETE CASCADE,
    outbound_id INTEGER NOT NULL UNIQUE REFERENCES messages ON DELETE CASCADE,
    reply_id INTEGER NOT NULL UNIQUE REFERENCES messages ON DELETE CASCADE,
    consumed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

PRAGMA user_version = 1;
COMMIT;
