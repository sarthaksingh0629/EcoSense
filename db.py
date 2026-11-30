"""SQLite database layer for EcoSense Smart Waste IoT Dashboard."""

from __future__ import annotations

import math
import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ECOSENSE_DB_PATH", os.path.join(BASE_DIR, "ecosense.db"))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(dt: datetime | None = None) -> str:
    target = dt or utc_now()
    return target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _derive_led_and_buzzer(
    fill_pct: float, silenced: bool = False
) -> tuple[str, int, str, str]:
    if fill_pct >= 85.0:
        led_state = "RED SOLID (CRITICAL)"
        led_on = 1
        if silenced:
            return led_state, led_on, "SILENT • Remotely Muted", "SILENT"
        return led_state, led_on, "ACTIVE • Alarm Sounding (>85%)", "ACTIVE"
    if fill_pct >= 70.0:
        return "AMBER BLINKING (1.2Hz)", 1, "STANDBY • Armed >85%", "SILENT"
    return "GREEN PULSE (NOMINAL)", 0, "SILENT • Armed >85%", "SILENT"


def _migrate_nodes_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(nodes)").fetchall()}
    if "led_on" not in cols:
        conn.execute("ALTER TABLE nodes ADD COLUMN led_on INTEGER NOT NULL DEFAULT 1")
    if "buzzer_active" not in cols:
        conn.execute("ALTER TABLE nodes ADD COLUMN buzzer_active TEXT NOT NULL DEFAULT 'SILENT'")
    if "buzzer_silenced" not in cols:
        conn.execute("ALTER TABLE nodes ADD COLUMN buzzer_silenced INTEGER NOT NULL DEFAULT 0")


def init_db() -> None:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    with get_conn() as conn:
        conn.executescript(schema_sql)
        _migrate_nodes_columns(conn)
        count = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        if count == 0:
            _seed_data(conn)
        else:
            # Ensure derived LED/buzzer flags are consistent on existing rows
            rows = conn.execute("SELECT id, fill_pct, buzzer_silenced FROM nodes").fetchall()
            for r in rows:
                led_s, led_on, buz_s, buz_act = _derive_led_and_buzzer(
                    float(r["fill_pct"]), bool(r["buzzer_silenced"])
                )
                conn.execute(
                    "UPDATE nodes SET led_state=?, led_on=?, buzzer_state=?, buzzer_active=? WHERE id=?",
                    (led_s, led_on, buz_s, buz_act, r["id"]),
                )


def _seed_data(conn: sqlite3.Connection) -> None:
    now = utc_now()
    nodes = [
        (
            "SB-0492",
            "Node #SB-0492 — North Plaza Public Bin",
            "Zone 4B - Central Compactor 03",
            "LoRaWAN AS923",
            "Dual Optical + Ultrasonic HC-SR04 Arrays",
            "Municipal Gateway GW-09B",
            "v2.4.1-rc2",
            100.0,
            1000.0,
            84.1,
            16.2,
            119.4,
            142.0,
            4.8,
            94,
            3.92,
            -68,
            18,
            "AMBER BLINKING (1.2Hz)",
            "STANDBY • Armed >90%",
            "CLOSED",
            342,
            23.4,
            48.2,
            12,
            0.4,
            "Route #07",
            "Compactor Truck #T-14",
            4.2,
            18,
            utc_iso(now - timedelta(seconds=3)),
        ),
        (
            "SB-0491",
            "Node #SB-0491 — North Recycling Vault",
            "Zone 4A - North Recycling Vault",
            "LoRaWAN AS923",
            "Ultrasonic HC-SR04 + Load Cell Bridge",
            "Municipal Gateway GW-09A",
            "v2.4.1-rc2",
            120.0,
            1200.0,
            52.4,
            57.1,
            78.6,
            125.0,
            2.1,
            88,
            3.84,
            -72,
            21,
            "GREEN PULSE (NOMINAL)",
            "IDLE • Armed >90%",
            "CLOSED",
            189,
            21.8,
            44.0,
            8,
            0.2,
            "Route #04",
            "Recycling Unit #R-03",
            7.8,
            29,
            utc_iso(now - timedelta(seconds=6)),
        ),
        (
            "SB-0510",
            "Node #SB-0510 — Commercial Hub 12",
            "Zone 2C - Commercial Hub 12",
            "NB-IoT Cat-NB2",
            "Radar 24GHz + BME688 Gas Array",
            "Metro Cell Tower CT-12",
            "v2.4.2-prod",
            100.0,
            1000.0,
            91.6,
            8.4,
            138.2,
            151.0,
            6.2,
            79,
            3.76,
            -79,
            26,
            "RED SOLID (CRITICAL)",
            "ACTIVE • Continuous Alert (>85%)",
            "CLOSED",
            518,
            25.9,
            54.5,
            24,
            0.7,
            "Route #07",
            "Compactor Truck #T-14",
            1.6,
            7,
            utc_iso(now - timedelta(seconds=2)),
        ),
        (
            "SB-0108",
            "Node #SB-0108 — Civic Square Bins",
            "Zone 1A - Civic Square Bins",
            "LoRaWAN AS923",
            "Dual Optical + Ultrasonic HC-SR04 Arrays",
            "Municipal Gateway GW-02C",
            "v2.4.1-rc2",
            100.0,
            800.0,
            34.0,
            66.0,
            38.1,
            140.0,
            1.4,
            97,
            3.98,
            -63,
            14,
            "GREEN PULSE (NOMINAL)",
            "IDLE • Armed >90%",
            "CLOSED",
            114,
            20.6,
            41.3,
            6,
            0.1,
            "Route #02",
            "Electric Sweeper #E-09",
            9.5,
            35,
            utc_iso(now - timedelta(seconds=4)),
        ),
    ]

    conn.executemany(
        """
        INSERT INTO nodes (
            id, name, zone, protocol, sensor_array, gateway, firmware,
            nominal_depth_cm, capacity_liters, fill_pct, headspace_cm, mass_kg,
            density_kg_m3, rate_pct_hr, battery_pct, battery_v, rssi_dbm, ping_ms,
            led_state, buzzer_state, lid_state, lid_cycles, temp_c, humidity_pct,
            ch4_ppm, tilt_deg, route_id, truck_id, truck_dist_km, truck_eta_min,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        nodes,
    )

    # Seed 7 days of hourly/15-min telemetry history for smooth 1h/6h/12h/24h/7d curves
    history_rows = []
    for node in nodes:
        node_id = node[0]
        nominal_depth = node[7]
        current_fill = node[9]
        density = node[12]
        base_temp = node[22]
        base_hum = node[23]
        base_ch4 = node[24]

        # Generate 168 points over 7 days + dense 5-min points for last 12h
        total_points = 144  # 12h at 5-min intervals
        start_fill = max(12.0, current_fill - 65.0)
        for i in range(total_points):
            frac = i / max(1, total_points - 1)
            dt = now - timedelta(minutes=5 * (total_points - 1 - i))
            # Smooth S-curve + lunch/evening rush bumps
            wave = 3.5 * math.sin(frac * math.pi * 3.0)
            fill = min(98.0, max(5.0, start_fill + (current_fill - start_fill) * (frac ** 0.9) + wave * (1 - frac)))
            if i == total_points - 1:
                fill = current_fill
            headspace = round(nominal_depth * (1.0 - fill / 100.0), 1)
            mass = round((fill / 100.0) * (node[8] / 1000.0) * density, 1)
            history_rows.append(
                (
                    node_id,
                    utc_iso(dt),
                    round(fill, 1),
                    headspace,
                    mass,
                    round(base_temp + math.sin(frac * 6) * 0.8, 1),
                    round(base_hum + math.cos(frac * 5) * 1.5, 1),
                    max(4, int(base_ch4 + math.sin(frac * 4) * 2)),
                )
            )

        # Also add older 6-hourly points for 7d view (days -7 to -0.5)
        for h in range(12, 168, 3):
            dt = now - timedelta(hours=h)
            cycle_fill = max(10.0, min(88.0, ((h % 36) / 36.0) * 75.0 + 12.0))
            headspace = round(nominal_depth * (1.0 - cycle_fill / 100.0), 1)
            mass = round((cycle_fill / 100.0) * (node[8] / 1000.0) * density, 1)
            history_rows.append(
                (
                    node_id,
                    utc_iso(dt),
                    round(cycle_fill, 1),
                    headspace,
                    mass,
                    round(base_temp - 0.5, 1),
                    round(base_hum + 1.0, 1),
                    max(4, base_ch4 - 2),
                )
            )

    conn.executemany(
        """
        INSERT INTO telemetry_history (
            node_id, recorded_at, fill_pct, headspace_cm, mass_kg, temp_c, humidity_pct, ch4_ppm
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        history_rows,
    )

    sample_logs = [
        ("Environmental Scan (Gas/VOC)", "BME688 Electrochemical", "Nominal", "ch4:12ppm • t:23.4C • rh:48.2%", "Safe Atmosphere", 0),
        ("Buzzer Policy Auto-Armed", "Actuator PWM Controller", "Info", "buzzer:standby • trigger_lvl:>90%", "Profile Synced", 0),
        ("Heartbeat & Health Ping", "LoRaWAN AS923 Gateway", "Nominal", "vbat:3.92V • rssi:-68 • ack:14ms", "Keepalive OK", 0),
        ("Lid Mechanical Cycle", "Reed Switch Pin D4", "Info", "state:closed • cycle:342", "Logged to Telemetry Buffer", 0),
        ("Fill Threshold Warning", "Sensor: HC-SR04_Array_01", "Warning", "fill:84.1% • dist:16.2cm", "Route Dispatch Alert Queued", 0),
    ]

    log_rows = []
    for node in nodes:
        node_id = node[0]
        for idx, (ev, src, sev, payload, act, ack) in enumerate(sample_logs):
            dt = now - timedelta(minutes=(len(sample_logs) - idx) * 3)
            if node_id == "SB-0510" and sev == "Warning":
                sev = "Critical"
                ev = "Critical Overflow Threshold"
                payload = "fill:91.6% • dist:8.4cm"
                act = "Immediate Dispatch Escalated"
            log_rows.append((node_id, utc_iso(dt), ev, src, sev, payload, act, ack))

    conn.executemany(
        """
        INSERT INTO diagnostic_logs (
            node_id, created_at, event_type, source, severity, raw_payload, automated_action, acknowledged
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        log_rows,
    )


def list_nodes() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM nodes ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def get_node(node_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        return dict(row) if row else None


def get_history(node_id: str, range_key: str = "12h") -> list[dict[str, Any]]:
    hours_map = {"1h": 1, "6h": 6, "12h": 12, "24h": 24, "7d": 168}
    hours = hours_map.get(range_key, 12)
    since = utc_iso(utc_now() - timedelta(hours=hours))

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT recorded_at, fill_pct, headspace_cm, mass_kg, temp_c, humidity_pct, ch4_ppm
            FROM telemetry_history
            WHERE node_id = ? AND recorded_at >= ?
            ORDER BY recorded_at ASC
            """,
            (node_id, since),
        ).fetchall()

    points = [dict(r) for r in rows]
    # Downsample if huge so SVG stays crisp and fast
    if len(points) > 48:
        step = max(1, len(points) // 48)
        sampled = points[::step]
        if sampled[-1] != points[-1]:
            sampled.append(points[-1])
        return sampled
    return points


def get_logs(
    node_id: str, page: int = 1, limit: int = 5, severity: str = "ALL"
) -> dict[str, Any]:
    page = max(1, page)
    limit = max(1, min(50, limit))
    offset = (page - 1) * limit

    where = "WHERE node_id = ?"
    params: list[Any] = [node_id]
    if severity and severity.upper() != "ALL":
        where += " AND severity = ?"
        params.append(severity)

    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM diagnostic_logs {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT * FROM diagnostic_logs
            {where}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    return {
        "items": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": max(1, math.ceil(total / limit)),
    }


def acknowledge_log(node_id: str, log_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE diagnostic_logs SET acknowledged = 1 WHERE id = ? AND node_id = ?",
            (log_id, node_id),
        )
        row = conn.execute(
            "SELECT * FROM diagnostic_logs WHERE id = ? AND node_id = ?",
            (log_id, node_id),
        ).fetchone()
        return dict(row) if row else None


def ingest_telemetry(payload: dict[str, Any]) -> dict[str, Any] | None:
    node_id = payload.get("node_id")
    if not node_id:
        return None

    now_iso = utc_iso()
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        if not existing:
            return None

        node = dict(existing)
        # Support ESP32-WROOM payloads using distance_cm / headspace_cm / fill_pct
        if "fill_pct" in payload:
            fill_pct = float(payload["fill_pct"])
        elif "distance_cm" in payload:
            dist = float(payload["distance_cm"])
            fill_pct = 100.0 * (1.0 - dist / max(1.0, float(node["nominal_depth_cm"])))
        else:
            fill_pct = float(node["fill_pct"])

        fill_pct = round(max(0.0, min(100.0, fill_pct)), 1)
        raw_headspace = payload.get("headspace_cm", payload.get("distance_cm"))
        headspace_cm = round(
            float(
                raw_headspace
                if raw_headspace is not None
                else node["nominal_depth_cm"] * (1.0 - fill_pct / 100.0)
            ),
            1,
        )
        mass_kg = round(
            float(
                payload.get(
                    "mass_kg",
                    (fill_pct / 100.0)
                    * (node["capacity_liters"] / 1000.0)
                    * node["density_kg_m3"],
                )
            ),
            1,
        )
        temp_c = round(float(payload.get("temp_c", node["temp_c"])), 1)
        humidity_pct = round(float(payload.get("humidity_pct", node["humidity_pct"])), 1)
        ch4_ppm = int(payload.get("ch4_ppm", node["ch4_ppm"]))
        tilt_deg = round(float(payload.get("tilt_deg", node["tilt_deg"])), 1)
        rssi_dbm = int(payload.get("rssi_dbm", node["rssi_dbm"]))
        ping_ms = int(payload.get("ping_ms", node["ping_ms"]))
        lid_cycles = int(payload.get("lid_cycles", node["lid_cycles"]))
        silenced = bool(node.get("buzzer_silenced", 0))
        if fill_pct < 70.0:
            silenced = False  # Auto-reset silence when bin is emptied below warning

        led_state, led_on, buzzer_state, buzzer_active = _derive_led_and_buzzer(fill_pct, silenced)

        # Allow explicit ESP32 hardware overrides if provided
        if "led" in payload:
            led_val = payload["led"]
            led_on = 1 if (led_val is True or str(led_val).upper() in ("ON", "1", "TRUE")) else 0
            led_state = "BIN FULL ALERT (ON)" if led_on else "NORMAL (OFF)"
        if "buzzer" in payload and not silenced:
            buz_val = str(payload["buzzer"]).upper()
            if buz_val in ("ACTIVE", "ON", "1"):
                buzzer_active = "ACTIVE"
                buzzer_state = "ACTIVE • Alarm Sounding"
            elif buz_val in ("SILENT", "OFF", "0"):
                buzzer_active = "SILENT"
                buzzer_state = "SILENT • Standby"

        conn.execute(
            """
            UPDATE nodes
            SET fill_pct = ?, headspace_cm = ?, mass_kg = ?,
                temp_c = ?, humidity_pct = ?, ch4_ppm = ?, tilt_deg = ?,
                rssi_dbm = ?, ping_ms = ?, lid_cycles = ?,
                led_state = ?, led_on = ?, buzzer_state = ?, buzzer_active = ?,
                buzzer_silenced = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                fill_pct,
                headspace_cm,
                mass_kg,
                temp_c,
                humidity_pct,
                ch4_ppm,
                tilt_deg,
                rssi_dbm,
                ping_ms,
                lid_cycles,
                led_state,
                led_on,
                buzzer_state,
                buzzer_active,
                1 if silenced else 0,
                now_iso,
                node_id,
            ),
        )

        conn.execute(
            """
            INSERT INTO telemetry_history (
                node_id, recorded_at, fill_pct, headspace_cm, mass_kg, temp_c, humidity_pct, ch4_ppm
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node_id,
                now_iso,
                fill_pct,
                headspace_cm,
                mass_kg,
                temp_c,
                humidity_pct,
                ch4_ppm,
            ),
        )

        if payload.get("log_event"):
            sev = "Critical" if fill_pct >= 85 else ("Warning" if fill_pct >= 70 else "Nominal")
            conn.execute(
                """
                INSERT INTO diagnostic_logs (
                    node_id, created_at, event_type, source, severity, raw_payload, automated_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    now_iso,
                    payload["log_event"],
                    payload.get("source", "HC-SR04_Array_01"),
                    sev,
                    f"fill:{fill_pct}% • dist:{headspace_cm}cm • ch4:{ch4_ppm}ppm",
                    "Telemetry Persisted to SQLite",
                ),
            )

        updated = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        return dict(updated)


def trigger_action(node_id: str, action: str) -> dict[str, Any] | None:
    now_iso = utc_iso()
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        if not existing:
            return None
        node = dict(existing)

        if action == "chirp":
            conn.execute(
                """
                INSERT INTO diagnostic_logs (
                    node_id, created_at, event_type, source, severity, raw_payload, automated_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    now_iso,
                    "Acoustic Piezo Test Chirp",
                    "Actuator PWM Controller",
                    "Info",
                    "freq:2400Hz • dur:250ms • spl:78dB",
                    "Manual Chirp Executed",
                ),
            )
            conn.execute(
                "INSERT INTO dispatches (node_id, action_type, status, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (node_id, "TEST_CHIRP", "COMPLETED", "Piezo buzzer test chirp acknowledged", now_iso),
            )
        elif action == "recalibrate":
            conn.execute(
                "UPDATE nodes SET tilt_deg = 0.1, updated_at = ? WHERE id = ?",
                (now_iso, node_id),
            )
            conn.execute(
                """
                INSERT INTO diagnostic_logs (
                    node_id, created_at, event_type, source, severity, raw_payload, automated_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    now_iso,
                    "Sensor Zero-Tare & Recalibration",
                    "HC-SR04 + Load Cell HX711",
                    "Nominal",
                    f"depth:{node['nominal_depth_cm']}cm • tare:0.0kg • offset:0.1°",
                    "Calibration Profile Saved",
                ),
            )
            conn.execute(
                "INSERT INTO dispatches (node_id, action_type, status, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (node_id, "RECALIBRATE", "COMPLETED", "Ultrasonic & load cell tare recalibrated", now_iso),
            )
        elif action == "silence":
            new_silenced = 0 if bool(node.get("buzzer_silenced", 0)) else 1
            led_s, led_on, buz_s, buz_act = _derive_led_and_buzzer(
                float(node["fill_pct"]), bool(new_silenced)
            )
            conn.execute(
                """
                UPDATE nodes
                SET buzzer_silenced = ?, buzzer_active = ?, buzzer_state = ?,
                    led_state = ?, led_on = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_silenced, buz_act, buz_s, led_s, led_on, now_iso, node_id),
            )
            conn.execute(
                """
                INSERT INTO diagnostic_logs (
                    node_id, created_at, event_type, source, severity, raw_payload, automated_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    now_iso,
                    "Remote Buzzer Silence Toggled",
                    "Actuator PWM Controller",
                    "Info",
                    f"buzzer:{buz_act} • silenced:{bool(new_silenced)}",
                    "Piezo Muted Remotely" if new_silenced else "Piezo Re-Armed",
                ),
            )
        elif action == "dispatch":
            conn.execute(
                """
                INSERT INTO dispatches (node_id, action_type, truck_id, status, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    "PICKUP_DISPATCH",
                    node["truck_id"],
                    "DISPATCHED",
                    f"{node['route_id']} pickup dispatched (ETA {node['truck_eta_min']}m)",
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO diagnostic_logs (
                    node_id, created_at, event_type, source, severity, raw_payload, automated_action
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id,
                    now_iso,
                    "Fleet Pickup Dispatched",
                    "Route Optimization Engine",
                    "Info",
                    f"truck:{node['truck_id']} • eta:{node['truck_eta_min']}m • fill:{node['fill_pct']}%",
                    f"{node['route_id']} Confirmed",
                ),
            )
        else:
            return None

        updated = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        return {"node": dict(updated), "action": action, "timestamp": now_iso}


def simulate_step() -> list[dict[str, Any]]:
    """Advance all nodes slightly with realistic IoT sensor jitter and persist to SQLite."""
    updated_nodes: list[dict[str, Any]] = []
    for node in list_nodes():
        delta_fill = random.uniform(-0.1, 0.35)
        new_fill = round(max(5.0, min(98.5, node["fill_pct"] + delta_fill)), 1)
        new_temp = round(node["temp_c"] + random.uniform(-0.1, 0.1), 1)
        new_hum = round(max(20.0, min(90.0, node["humidity_pct"] + random.uniform(-0.2, 0.2))), 1)
        new_ch4 = max(4, min(60, node["ch4_ppm"] + random.choice([-1, 0, 0, 1])))
        new_ping = max(9, min(45, node["ping_ms"] + random.randint(-2, 2)))
        new_rssi = max(-95, min(-55, node["rssi_dbm"] + random.randint(-1, 1)))
        lid_inc = 1 if random.random() < 0.25 else 0

        res = ingest_telemetry(
            {
                "node_id": node["id"],
                "fill_pct": new_fill,
                "temp_c": new_temp,
                "humidity_pct": new_hum,
                "ch4_ppm": new_ch4,
                "ping_ms": new_ping,
                "rssi_dbm": new_rssi,
                "lid_cycles": node["lid_cycles"] + lid_inc,
                "log_event": "Periodic Telemetry Frame" if random.random() < 0.2 else None,
            }
        )
        if res:
            updated_nodes.append(res)
    return updated_nodes
