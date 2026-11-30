-- EcoSense Smart Waste IoT - SQLite Schema

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    zone TEXT NOT NULL,
    protocol TEXT NOT NULL DEFAULT 'LoRaWAN AS923',
    sensor_array TEXT NOT NULL DEFAULT 'Dual Optical + Ultrasonic HC-SR04 Arrays',
    gateway TEXT NOT NULL DEFAULT 'Municipal Gateway GW-09B',
    firmware TEXT NOT NULL DEFAULT 'v2.4.1-rc2',
    nominal_depth_cm REAL NOT NULL DEFAULT 100.0,
    capacity_liters REAL NOT NULL DEFAULT 1000.0,
    fill_pct REAL NOT NULL DEFAULT 0.0,
    headspace_cm REAL NOT NULL DEFAULT 100.0,
    mass_kg REAL NOT NULL DEFAULT 0.0,
    density_kg_m3 REAL NOT NULL DEFAULT 142.0,
    rate_pct_hr REAL NOT NULL DEFAULT 0.0,
    battery_pct INTEGER NOT NULL DEFAULT 94,
    battery_v REAL NOT NULL DEFAULT 3.92,
    rssi_dbm INTEGER NOT NULL DEFAULT -68,
    ping_ms INTEGER NOT NULL DEFAULT 18,
    led_state TEXT NOT NULL DEFAULT 'AMBER BLINKING (1.2Hz)',
    led_on INTEGER NOT NULL DEFAULT 1,
    buzzer_state TEXT NOT NULL DEFAULT 'STANDBY • Armed >90%',
    buzzer_active TEXT NOT NULL DEFAULT 'SILENT',
    buzzer_silenced INTEGER NOT NULL DEFAULT 0,
    lid_state TEXT NOT NULL DEFAULT 'CLOSED',
    lid_cycles INTEGER NOT NULL DEFAULT 342,
    temp_c REAL NOT NULL DEFAULT 23.4,
    humidity_pct REAL NOT NULL DEFAULT 48.2,
    ch4_ppm INTEGER NOT NULL DEFAULT 12,
    tilt_deg REAL NOT NULL DEFAULT 0.4,
    route_id TEXT NOT NULL DEFAULT 'Route #07',
    truck_id TEXT NOT NULL DEFAULT 'Compactor Truck #T-14',
    truck_dist_km REAL NOT NULL DEFAULT 4.2,
    truck_eta_min INTEGER NOT NULL DEFAULT 18,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS telemetry_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    recorded_at TEXT NOT NULL,
    fill_pct REAL NOT NULL,
    headspace_cm REAL NOT NULL,
    mass_kg REAL NOT NULL,
    temp_c REAL NOT NULL,
    humidity_pct REAL NOT NULL,
    ch4_ppm INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_node_time
    ON telemetry_history(node_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS diagnostic_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    event_type TEXT NOT NULL,
    source TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('Nominal', 'Info', 'Warning', 'Critical')),
    raw_payload TEXT NOT NULL,
    automated_action TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_logs_node_time
    ON diagnostic_logs(node_id, id DESC);

CREATE TABLE IF NOT EXISTS dispatches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    action_type TEXT NOT NULL,
    truck_id TEXT,
    status TEXT NOT NULL DEFAULT 'QUEUED',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
