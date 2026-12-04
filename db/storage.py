from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from models.types import BirthDetails, ChartResult

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | Path) -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)


def save_birth_record(db_path: str | Path, birth: BirthDetails) -> int:
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO birth_records (
                name, gender, date_of_birth, time_of_birth,
                country, state, district, birthplace,
                latitude, longitude, timezone_name, utc_offset_hours, dst_hours, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                birth.name,
                birth.gender,
                birth.date_of_birth,
                birth.time_of_birth,
                birth.country,
                birth.state,
                birth.district,
                birth.birthplace,
                birth.latitude,
                birth.longitude,
                birth.timezone_name,
                birth.utc_offset_hours,
                birth.dst_hours,
                birth.notes,
            ),
        )
        return int(cur.lastrowid)


def list_birth_records(db_path: str | Path) -> List[BirthDetails]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM birth_records ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return [
        BirthDetails(
            id=row["id"],
            name=row["name"],
            gender=row["gender"],
            date_of_birth=row["date_of_birth"],
            time_of_birth=row["time_of_birth"],
            country=row["country"],
            state=row["state"],
            district=row["district"],
            birthplace=row["birthplace"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            timezone_name=row["timezone_name"],
            utc_offset_hours=row["utc_offset_hours"],
            dst_hours=row["dst_hours"],
            notes=row["notes"],
        )
        for row in rows
    ]


def delete_birth_record(db_path: str | Path, record_id: int) -> None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM birth_records WHERE id = ?", (record_id,))


def save_chart_snapshot(
    db_path: str | Path,
    birth_record_id: int,
    chart: ChartResult,
) -> int:
    init_db(db_path)
    payload = asdict(chart)
    payload["system"] = chart.system.value
    payload["verification_status"] = chart.verification_status.value
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO chart_snapshots (
                birth_record_id, system, ayanamsa_name, verification_status, payload_json
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                birth_record_id,
                chart.system.value,
                chart.ayanamsa_name,
                chart.verification_status.value,
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid)


def get_latest_snapshots(
    db_path: str | Path,
    birth_record_id: int,
) -> Dict[str, Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT system, payload_json, created_at
            FROM chart_snapshots
            WHERE birth_record_id = ?
            ORDER BY id DESC
            """,
            (birth_record_id,),
        ).fetchall()
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        sys_key = row["system"]
        if sys_key not in out:
            out[sys_key] = json.loads(row["payload_json"])
    return out
