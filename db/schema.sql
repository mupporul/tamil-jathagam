CREATE TABLE IF NOT EXISTS birth_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    gender TEXT DEFAULT '',
    date_of_birth TEXT NOT NULL,
    time_of_birth TEXT NOT NULL,
    country TEXT NOT NULL,
    state TEXT NOT NULL,
    district TEXT NOT NULL,
    birthplace TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    timezone_name TEXT NOT NULL,
    utc_offset_hours REAL NOT NULL,
    dst_hours REAL NOT NULL DEFAULT 0.0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chart_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    birth_record_id INTEGER NOT NULL,
    system TEXT NOT NULL, -- 'thirukanitha' or 'vakya'
    ayanamsa_name TEXT NOT NULL,
    verification_status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (birth_record_id) REFERENCES birth_records(id) ON DELETE CASCADE
);
