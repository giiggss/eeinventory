"""SQLite storage, first-run seeding and audit helpers."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    serial TEXT NOT NULL UNIQUE,
    device_name TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    manufacturer TEXT NOT NULL DEFAULT '',
    device_type TEXT NOT NULL DEFAULT '',
    device_category TEXT NOT NULL DEFAULT '',
    formfactor TEXT NOT NULL DEFAULT '',
    site_code TEXT NOT NULL DEFAULT '',
    site_name TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    current_user TEXT NOT NULL DEFAULT '',
    employee_name TEXT NOT NULL DEFAULT '',
    ul_id TEXT NOT NULL DEFAULT '',
    warranty_status TEXT NOT NULL DEFAULT '',
    warranty_start TEXT NOT NULL DEFAULT '',
    warranty_end TEXT NOT NULL DEFAULT '',
    warranty_years TEXT NOT NULL DEFAULT '',
    processor TEXT NOT NULL DEFAULT '',
    memory TEXT NOT NULL DEFAULT '',
    harddrive TEXT NOT NULL DEFAULT '',
    is_shared INTEGER NOT NULL DEFAULT 0,
    replacement_status TEXT NOT NULL DEFAULT '',
    asset_owner TEXT NOT NULL DEFAULT '',
    device_status TEXT NOT NULL DEFAULT '',
    ad_state TEXT NOT NULL DEFAULT '',
    ad_os TEXT NOT NULL DEFAULT '',
    ad_excluded INTEGER NOT NULL DEFAULT 0,
    eurofins_domain TEXT NOT NULL DEFAULT '待确认',
    ul_new_serial TEXT NOT NULL DEFAULT '',
    old_device_destination TEXT NOT NULL DEFAULT '',
    raw_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS employees (
    user_id TEXT PRIMARY KEY,
    employee_number TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    employee_type TEXT NOT NULL DEFAULT '',
    manager TEXT NOT NULL DEFAULT '',
    status_date TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    business_unit TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    department_raw TEXT NOT NULL DEFAULT '',
    organization TEXT NOT NULL DEFAULT '',
    vip TEXT NOT NULL DEFAULT '',
    projected_end_date TEXT NOT NULL DEFAULT '',
    wave_flag TEXT NOT NULL DEFAULT '',
    ul_batch TEXT NOT NULL DEFAULT '',
    is_test INTEGER NOT NULL DEFAULT 0,
    confirmation_status TEXT NOT NULL DEFAULT '待确认',
    confirmation_note TEXT NOT NULL DEFAULT '',
    confirmed_by TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL DEFAULT '',
    raw_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS software (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_serial TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '其他',
    source TEXT NOT NULL DEFAULT 'manual',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_serial TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '',
    field TEXT NOT NULL,
    old_value TEXT NOT NULL DEFAULT '',
    new_value TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT '',
    entity_type TEXT NOT NULL DEFAULT 'device',
    entity_id TEXT NOT NULL DEFAULT '',
    entity_name TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS hr_sites (
    name TEXT PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS departments (
    name TEXT PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lab_sites (
    name TEXT PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    last_confirmer TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lab_confirmations (
    site TEXT NOT NULL,
    user_id TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '',
    has_pc INTEGER NOT NULL DEFAULT 0,
    site_mismatch INTEGER NOT NULL DEFAULT 0,
    machines TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    confirmer TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (site, user_id)
);

CREATE TABLE IF NOT EXISTS allocation_overrides (
    machine_key TEXT PRIMARY KEY,
    serial TEXT NOT NULL DEFAULT '',
    hostname TEXT NOT NULL DEFAULT '',
    employee_user_id TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lab_pc_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_name TEXT NOT NULL,
    serial TEXT NOT NULL DEFAULT '',
    os_version TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    network_status TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lab_pc_software (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    version TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    vendor TEXT NOT NULL DEFAULT '',
    license_type TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_devices_department ON devices(department);
CREATE INDEX IF NOT EXISTS idx_devices_site ON devices(site_name);
CREATE INDEX IF NOT EXISTS idx_devices_type ON devices(device_type);
CREATE INDEX IF NOT EXISTS idx_devices_owner ON devices(asset_owner);
CREATE INDEX IF NOT EXISTS idx_devices_status ON devices(device_status);
CREATE INDEX IF NOT EXISTS idx_devices_domain ON devices(eurofins_domain);
CREATE INDEX IF NOT EXISTS idx_devices_ul ON devices(ul_id);
CREATE INDEX IF NOT EXISTS idx_software_serial ON software(device_serial);
CREATE INDEX IF NOT EXISTS idx_lab_pc_software_record ON lab_pc_software(record_id);
CREATE INDEX IF NOT EXISTS idx_audit_serial ON audit_log(device_serial);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
"""

FIELD_LABELS = {
    "asset_owner": "资产归属（Asset Ownership）",
    "device_status": "设备状态（Device Status）",
    "eurofins_domain": "Eurofins 域（Eurofins Domain）",
    "ul_new_serial": "UL 新机序列号（UL New Serial）",
    "old_device_destination": "旧机去向（Old Device Destination）",
    "department": "部门（Department）",
}

WRITE_FIELDS = [
    "asset_owner",
    "device_status",
    "eurofins_domain",
    "ul_new_serial",
    "old_device_destination",
]


def now_str() -> str:
    tz = dt.timezone(dt.timedelta(hours=config.TZ_OFFSET))
    return dt.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def department_label(value: str) -> str:
    return value.strip() if value and value.strip() else config.UNASSIGNED_DEPARTMENT


def naming_prefill(device_name: str):
    """All 304 ledger devices are Eurofins assets: PTCN = joined-domain office PC, I/O = non-office."""
    name = (device_name or "").strip()
    if name.upper().startswith("PTCN"):
        return "Eurofins", "是"
    return "Eurofins", "否"


def make_token(name: str) -> str:
    digest = hmac.new(
        config.APP_SECRET.encode("utf-8"),
        ("department:" + name).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest[:16]


def make_pc_token() -> str:
    digest = hmac.new(
        config.APP_SECRET.encode("utf-8"),
        b"lab-pc-collect",
        hashlib.sha256,
    ).hexdigest()
    return digest[:16]


def make_pc_site_token(name: str) -> str:
    digest = hmac.new(
        config.APP_SECRET.encode("utf-8"),
        ("lab-pc-site:" + name).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest[:16]


def refresh_departments(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT DISTINCT department FROM devices ORDER BY department"
    ).fetchall()
    names = [department_label(row["department"]) for row in rows]
    existing = {
        row["name"]: row["token"]
        for row in conn.execute("SELECT name, token FROM departments").fetchall()
    }
    order = 0
    for name in names:
        order += 1
        token = existing.get(name) or make_token(name)
        conn.execute(
            "INSERT INTO departments(name, token, sort_order) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET sort_order=excluded.sort_order",
            (name, token, order),
        )
    conn.commit()


def seed_if_empty(conn: sqlite3.Connection) -> bool:
    count = conn.execute("SELECT COUNT(*) AS c FROM devices").fetchone()["c"]
    if count:
        refresh_departments(conn)
        return False

    if not os.path.exists(config.SEED_PATH):
        raise RuntimeError("Seed file not found: " + config.SEED_PATH)

    with open(config.SEED_PATH, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    stamp = now_str()
    for item in payload.get("devices", []):
        prefilled_owner, prefilled_domain = naming_prefill(item.get("device_name", ""))
        asset_owner = item.get("asset_owner") or prefilled_owner
        eurofins_domain = item.get("eurofins_domain") or prefilled_domain
        conn.execute(
            """
            INSERT INTO devices(
                serial, device_name, model, manufacturer, device_type, device_category,
                formfactor, site_code, site_name, city, department, location, current_user,
                employee_name, ul_id, warranty_status, warranty_start, warranty_end,
                warranty_years, processor, memory, harddrive, is_shared, replacement_status,
                asset_owner, device_status, eurofins_domain, ul_new_serial,
                old_device_destination, raw_json, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                item["serial"],
                item.get("device_name", ""),
                item.get("model", ""),
                item.get("manufacturer", ""),
                item.get("device_type", ""),
                item.get("device_category", ""),
                item.get("formfactor", ""),
                item.get("site_code", ""),
                item.get("site_name", ""),
                item.get("city", ""),
                item.get("department", ""),
                item.get("location", ""),
                item.get("current_user", ""),
                item.get("employee_name", ""),
                item.get("ul_id", ""),
                item.get("warranty_status", ""),
                item.get("warranty_start", ""),
                item.get("warranty_end", ""),
                item.get("warranty_years", ""),
                item.get("processor", ""),
                item.get("memory", ""),
                item.get("harddrive", ""),
                int(item.get("is_shared", 0)),
                item.get("replacement_status", ""),
                asset_owner,
                "",
                eurofins_domain,
                "",
                "",
                json.dumps(item.get("raw", {}), ensure_ascii=False),
                stamp,
                stamp,
            ),
        )

    for item in payload.get("employees", []):
        conn.execute(
            """
            INSERT INTO employees(
                user_id, employee_number, name, first_name, last_name, title,
                employee_type, manager, status_date, location, email, business_unit,
                company, department_raw, organization, vip, projected_end_date,
                wave_flag, ul_batch, is_test, raw_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                item["user_id"],
                item.get("employee_number", ""),
                item.get("name", ""),
                item.get("first_name", ""),
                item.get("last_name", ""),
                item.get("title", ""),
                item.get("employee_type", ""),
                item.get("manager", ""),
                item.get("status_date", ""),
                item.get("location", ""),
                item.get("email", ""),
                item.get("business_unit", ""),
                item.get("company", ""),
                item.get("department_raw", ""),
                item.get("organization", ""),
                item.get("vip", ""),
                item.get("projected_end_date", ""),
                item.get("wave_flag", ""),
                item.get("ul_batch", ""),
                int(item.get("is_test", 0)),
                json.dumps(item.get("raw", {}), ensure_ascii=False),
            ),
        )

    for item in payload.get("software", []):
        conn.execute(
            """
            INSERT INTO software(device_serial, name, version, category, source, created_by, created_at)
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                item["device_serial"],
                item.get("name", ""),
                item.get("version", ""),
                item.get("category", "其他"),
                item.get("source", "import"),
                "系统导入 / Import",
                stamp,
            ),
        )

    meta = {
        "seed_generated_at": payload.get("generated_at", ""),
        "seed_source": payload.get("source", ""),
        "seeded_at": stamp,
    }
    for key, value in meta.items():
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)", (key, value))
    conn.commit()
    refresh_departments(conn)
    return True


def migrate(conn: sqlite3.Connection) -> None:
    device_columns = {row["name"] for row in conn.execute("PRAGMA table_info(devices)").fetchall()}
    for name, definition in [
        ("ad_state", "TEXT NOT NULL DEFAULT ''"),
        ("ad_os", "TEXT NOT NULL DEFAULT ''"),
        ("ad_excluded", "INTEGER NOT NULL DEFAULT 0"),
    ]:
        if name not in device_columns:
            conn.execute(f"ALTER TABLE devices ADD COLUMN {name} {definition}")

    columns = {row["name"] for row in conn.execute("PRAGMA table_info(employees)").fetchall()}
    additions = [
        ("ul_batch", "TEXT NOT NULL DEFAULT ''"),
        ("confirmation_status", "TEXT NOT NULL DEFAULT '待确认'"),
        ("confirmation_note", "TEXT NOT NULL DEFAULT ''"),
        ("confirmed_by", "TEXT NOT NULL DEFAULT ''"),
        ("confirmed_at", "TEXT NOT NULL DEFAULT ''"),
        ("is_test", "INTEGER NOT NULL DEFAULT 0"),
    ]
    added_batch = False
    for name, definition in additions:
        if name not in columns:
            conn.execute(f"ALTER TABLE employees ADD COLUMN {name} {definition}")
            added_batch = added_batch or name == "ul_batch"
    if added_batch:
        conn.execute(
            "UPDATE employees SET ul_batch = ? WHERE wave_flag = 'Yes'",
            (config.DEFAULT_UL_BATCH,),
        )

    audit_columns = {row["name"] for row in conn.execute("PRAGMA table_info(audit_log)").fetchall()}
    for name, definition in [
        ("entity_type", "TEXT NOT NULL DEFAULT 'device'"),
        ("entity_id", "TEXT NOT NULL DEFAULT ''"),
        ("entity_name", "TEXT NOT NULL DEFAULT ''"),
        ("site", "TEXT NOT NULL DEFAULT ''"),
    ]:
        if name not in audit_columns:
            conn.execute(f"ALTER TABLE audit_log ADD COLUMN {name} {definition}")
    lab_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(lab_confirmations)").fetchall()
    }
    if "site_mismatch" not in lab_columns:
        conn.execute(
            "ALTER TABLE lab_confirmations ADD COLUMN site_mismatch INTEGER NOT NULL DEFAULT 0"
        )
    pc_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(lab_pc_records)").fetchall()
    }
    if "site" not in pc_columns:
        conn.execute(
            "ALTER TABLE lab_pc_records ADD COLUMN site TEXT NOT NULL DEFAULT ''"
        )
    if "comment" not in pc_columns:
        conn.execute(
            "ALTER TABLE lab_pc_records ADD COLUMN comment TEXT NOT NULL DEFAULT ''"
        )
    if "network_status" not in pc_columns:
        conn.execute(
            "ALTER TABLE lab_pc_records ADD COLUMN network_status TEXT NOT NULL DEFAULT ''"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_lab_pc_records_site ON lab_pc_records(site)"
    )
    conn.commit()


def refresh_hr_sites(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT DISTINCT site_name FROM devices WHERE site_name != '' ORDER BY site_name"
    ).fetchall()
    for order, row in enumerate(rows, start=1):
        name = row["site_name"]
        token = hmac.new(
            config.APP_SECRET.encode("utf-8"),
            ("hr-site:" + name).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:16]
        conn.execute(
            "INSERT INTO hr_sites(name, token, sort_order) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET sort_order=excluded.sort_order",
            (name, token, order),
        )
    conn.commit()


def refresh_lab_sites(conn: sqlite3.Connection) -> None:
    for order, name in enumerate(config.SITE_LABELS.keys(), start=1):
        token = hmac.new(
            config.APP_SECRET.encode("utf-8"),
            ("lab-site:" + name).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:16]
        conn.execute(
            "INSERT INTO lab_sites(name, token, sort_order) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET sort_order=excluded.sort_order",
            (name, token, order),
        )
    conn.commit()


def prefill_naming(conn: sqlite3.Connection) -> None:
    done = conn.execute(
        "SELECT value FROM meta WHERE key = 'naming_prefill_v2'"
    ).fetchone()
    if done:
        return
    conn.execute("UPDATE devices SET asset_owner = 'Eurofins'")
    conn.execute(
        """
        UPDATE devices
        SET eurofins_domain = CASE
            WHEN UPPER(TRIM(device_name)) LIKE 'PTCN%' THEN '是'
            ELSE '否'
        END
        """
    )
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES('naming_prefill_v2', ?)", (now_str(),)
    )
    conn.commit()


def sync_ad_status(conn: sqlite3.Connection) -> None:
    """Store AD state/OS on ledger devices and flag Inactive + Windows 10."""
    path = os.path.join(os.path.dirname(config.SEED_PATH), "ad_export.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return
    rows = payload.get("rows", []) if isinstance(payload, dict) else payload
    sites = {"PTCN002", "PTCN019", "PTCN005"}

    def rank(row):
        return (
            1 if (row.get("location") or "") in sites else 0,
            1 if str(row.get("considered_active") or "") == "1" else 0,
            1 if (row.get("deployment_state") or "") == "Live" else 0,
        )

    chosen = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        serial = (row.get("serial") or "").strip().upper()
        if not serial:
            continue
        current = chosen.get(serial)
        if current is None or rank(row) > rank(current):
            chosen[serial] = row

    conn.execute("UPDATE devices SET ad_state = '', ad_os = '', ad_excluded = 0")
    for serial, row in chosen.items():
        state = (row.get("deployment_state") or "").strip()
        os_name = (row.get("os") or "").strip()
        excluded = 1 if state == "Inactive" and os_name.lower().startswith("windows 10") else 0
        conn.execute(
            "UPDATE devices SET ad_state = ?, ad_os = ?, ad_excluded = ? WHERE UPPER(serial) = ?",
            (state, os_name, excluded, serial),
        )
    conn.commit()


def init() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        migrate(conn)
        seed_if_empty(conn)
        prefill_naming(conn)
        sync_ad_status(conn)
        refresh_hr_sites(conn)
        refresh_lab_sites(conn)
    finally:
        conn.close()


def get_device(conn: sqlite3.Connection, serial: str):
    return conn.execute("SELECT * FROM devices WHERE serial = ?", (serial,)).fetchone()


def get_employee(conn: sqlite3.Connection, user_id: str):
    if not user_id:
        return None
    return conn.execute("SELECT * FROM employees WHERE user_id = ?", (user_id,)).fetchone()


def record_audit(conn, device, actor, field, old_value, new_value):
    conn.execute(
        """
        INSERT INTO audit_log(
            device_serial, device_name, department, actor, field, old_value, new_value,
            created_at, entity_type, entity_id, entity_name, site
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            device["serial"],
            device["device_name"],
            department_label(device["department"]),
            actor,
            field,
            old_value or "",
            new_value or "",
            now_str(),
            "device",
            device["serial"],
            device["device_name"],
            device["site_name"],
        ),
    )


def record_employee_audit(conn, employee, actor, field, old_value, new_value):
    site = ""
    location = employee["location"] or ""
    if "Chenhang" in location:
        site = "上海 ( 陈行公路2168)"
    elif "Jintang" in location:
        site = "Shanghai ( Jintang)"
    elif "Shenzhen" in location:
        site = "Shenzhen (Dabao)"
    conn.execute(
        """
        INSERT INTO audit_log(
            device_serial, device_name, department, actor, field, old_value, new_value,
            created_at, entity_type, entity_id, entity_name, site
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            "",
            "",
            "",
            actor,
            field,
            old_value or "",
            new_value or "",
            now_str(),
            "employee",
            employee["user_id"],
            employee["name"],
            site,
        ),
    )


def record_allocation_audit(conn, serial, hostname, actor, old_value, new_value, note=""):
    conn.execute(
        """
        INSERT INTO audit_log(
            device_serial, device_name, department, actor, field, old_value, new_value,
            created_at, entity_type, entity_id, entity_name, site
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            serial or "",
            hostname or "",
            "",
            actor,
            "办公电脑归属（Allocation）",
            old_value or "",
            (new_value or "") + ((" · " + note) if note else ""),
            now_str(),
            "allocation",
            serial or hostname or "",
            hostname or serial or "",
            "",
        ),
    )


def record_lab_audit(conn, site, employee, actor, old_value, new_value, note=""):
    conn.execute(
        """
        INSERT INTO audit_log(
            device_serial, device_name, department, actor, field, old_value, new_value,
            created_at, entity_type, entity_id, entity_name, site
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            "",
            "",
            "",
            actor,
            "实验室经理确认（Lab confirmation）",
            old_value or "",
            (new_value or "") + ((" · " + note) if note else ""),
            now_str(),
            "lab",
            employee["user_id"],
            employee["name"],
            site,
        ),
    )


def update_employee(conn, employee, actor, values: dict) -> int:
    labels = {
        "name": "姓名（Name）",
        "email": "邮箱（Email）",
        "employee_type": "员工类型（Employee Type）",
        "manager": "主管（Manager）",
        "confirmation_status": "确认状态（Confirmation Status）",
        "confirmation_note": "确认备注（Confirmation Note）",
    }
    changed = 0
    for field, label in labels.items():
        if field not in values:
            continue
        new_value = (values.get(field) or "").strip()
        old_value = (employee[field] or "").strip()
        if new_value == old_value:
            continue
        conn.execute(
            f"UPDATE employees SET {field} = ? WHERE user_id = ?",
            (new_value, employee["user_id"]),
        )
        record_employee_audit(conn, employee, actor, label, old_value, new_value)
        changed += 1
    if changed:
        conn.execute(
            "UPDATE employees SET confirmed_by = ?, confirmed_at = ? WHERE user_id = ?",
            (actor, now_str(), employee["user_id"]),
        )
    conn.commit()
    return changed


def update_device(conn, device, actor, values: dict, allow_department: bool) -> int:
    allowed = set(WRITE_FIELDS)
    if allow_department:
        allowed.add("department")
    changed = 0
    for field in list(allowed):
        if field not in values:
            continue
        new_value = (values.get(field) or "").strip()
        old_value = (device[field] or "").strip()
        if new_value == old_value:
            continue
        conn.execute(f"UPDATE devices SET {field} = ? WHERE serial = ?", (new_value, device["serial"]))
        record_audit(
            conn,
            device,
            actor,
            FIELD_LABELS.get(field, field),
            old_value,
            new_value,
        )
        changed += 1
    if changed:
        conn.execute(
            "UPDATE devices SET updated_at = ? WHERE serial = ?",
            (now_str(), device["serial"]),
        )
    conn.commit()
    return changed


def add_software(conn, device, actor, name, version, category):
    stamp = now_str()
    conn.execute(
        """
        INSERT INTO software(device_serial, name, version, category, source, created_by, created_at)
        VALUES(?,?,?,?,?,?,?)
        """,
        (device["serial"], name, version, category, "manual", actor, stamp),
    )
    record_audit(
        conn,
        device,
        actor,
        "软件记录（Software）",
        "",
        f"新增：{name} {version} [{category}]".strip(),
    )
    conn.execute("UPDATE devices SET updated_at = ? WHERE serial = ?", (stamp, device["serial"]))
    conn.commit()


def delete_software(conn, device, actor, software_id):
    row = conn.execute(
        "SELECT * FROM software WHERE id = ? AND device_serial = ?",
        (software_id, device["serial"]),
    ).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM software WHERE id = ?", (software_id,))
    record_audit(
        conn,
        device,
        actor,
        "软件记录（Software）",
        f"{row['name']} {row['version']} [{row['category']}]".strip(),
        "删除",
    )
    conn.execute("UPDATE devices SET updated_at = ? WHERE serial = ?", (now_str(), device["serial"]))
    conn.commit()
    return True
