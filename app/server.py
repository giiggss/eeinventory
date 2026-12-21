"""Small single-container HTTP application (standard library only)."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import sys
import traceback
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

from . import auth, config, db, html, pc_html

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
CSS_PATH = os.path.join(STATIC_DIR, "style.css")
AD_EXPORT_PATH = os.path.join(os.path.dirname(config.SEED_PATH), "ad_export.json")

AD_LOCATION_SITES = {
    "PTCN002": "上海 ( 陈行公路2168)",
    "PTCN019": "Shanghai ( Jintang)",
    "PTCN005": "Shenzhen (Dabao)",
}
HOSTNAME_SITE_PREFIXES = dict(AD_LOCATION_SITES)


def site_from_hostname(hostname):
    text = (hostname or "").strip().upper()
    for prefix, site in HOSTNAME_SITE_PREFIXES.items():
        if text.startswith(prefix):
            return site
    return None


def normalize_url_prefix(value):
    value = (value or "").strip()
    if not value or value == "/":
        return ""
    if not value.startswith("/"):
        value = "/" + value
    value = "/" + value.strip("/")
    return "" if value == "/" else value


AD_OFFICE_TYPES = {"PC: Laptop", "PC: Desktop", "PC"}

FILTER_KEYS = ["q", "site_name", "department", "device_type", "asset_owner", "device_status", "eurofins_domain", "ul_batch", "unprocessed", "wave0", "shared", "replacement", "include_inactive"]

NOTICES = {
    "saved": "修改已保存，并已记录变更。",
    "unchanged": "没有检测到变化。",
    "software_added": "软件记录已添加。",
    "software_deleted": "软件记录已删除。",
}
ERRORS = {
    "invalid": "提交的值不合法，请重新选择。",
    "denied": "没有权限修改这台设备。",
}


def load_css() -> bytes:
    try:
        with open(CSS_PATH, "rb") as handle:
            return handle.read()
    except OSError:
        return b"body{font-family:sans-serif}"


CSS_BYTES = load_css()


def safe_path(value: str, default: str) -> str:
    value = (value or "").strip()
    if value.startswith("/") and not value.startswith("//"):
        return value
    return default


def filters_from_query(query: dict) -> dict:
    return {key: (query.get(key, "") or "") for key in FILTER_KEYS}


def build_where(filters: dict, scope_department: str | None = None):
    clauses = ["d.device_category IN ('笔记本','台式机')"]
    if filters.get("include_inactive") != "1":
        clauses.append("d.ad_excluded = 0")
    params = []

    def eq(column, value):
        if column == "d.department" and value == config.UNASSIGNED_DEPARTMENT:
            value = "__blank__"
        if value == "__blank__":
            clauses.append(f"({column} IS NULL OR {column} = '')")
        elif value:
            clauses.append(f"{column} = ?")
            params.append(value)

    if filters.get("q"):
        like = f"%{filters['q'].strip()}%"
        clauses.append(
            "(d.serial LIKE ? OR d.device_name LIKE ? OR d.employee_name LIKE ? OR d.current_user LIKE ? OR d.ul_id LIKE ?)"
        )
        params.extend([like] * 5)

    eq("d.site_name", filters.get("site_name"))
    eq("d.department", filters.get("department"))
    eq("d.device_type", filters.get("device_type"))
    eq("d.asset_owner", filters.get("asset_owner"))
    eq("d.device_status", filters.get("device_status"))
    eq("d.eurofins_domain", filters.get("eurofins_domain"))

    if filters.get("shared") == "1":
        clauses.append("d.is_shared = 1")
    if filters.get("replacement"):
        clauses.append("d.replacement_status = ?")
        params.append(filters["replacement"])

    batch = filters.get("ul_batch") or (
        config.DEFAULT_UL_BATCH if filters.get("wave0") == "1" or filters.get("unprocessed") == "1" else ""
    )
    if batch:
        clauses.append("e.ul_batch = ?")
        params.append(batch)
    if filters.get("unprocessed") == "1":
        clauses.append("d.device_status != '已 retire'")

    if scope_department is not None:
        if scope_department == config.UNASSIGNED_DEPARTMENT:
            clauses.append("(d.department IS NULL OR d.department = '')")
        else:
            clauses.append("d.department = ?")
            params.append(scope_department)

    return " AND ".join(clauses), params


def distinct_options(conn, column):
    rows = conn.execute(
        f"SELECT DISTINCT {column} AS value FROM devices WHERE {column} IS NOT NULL AND {column} != '' ORDER BY value"
    ).fetchall()
    return [(row["value"], row["value"]) for row in rows]


def department_options(conn):
    rows = conn.execute("SELECT name FROM departments ORDER BY sort_order, name").fetchall()
    return [(row["name"], row["name"]) for row in rows]


def batch_options(conn, include_blank=False):
    values = list(config.UL_BATCH_VALUES)
    for row in conn.execute(
        "SELECT DISTINCT ul_batch FROM employees WHERE ul_batch IS NOT NULL AND ul_batch != '' ORDER BY ul_batch"
    ).fetchall():
        if row["ul_batch"] not in values:
            values.append(row["ul_batch"])
    options = [(value, value) for value in values]
    if include_blank:
        options.append(("__blank__", "未标记（No batch）"))
    return options


def hr_site_data(conn, site):
    employees = []
    for row in conn.execute("SELECT * FROM employees WHERE is_test = 0 ORDER BY name").fetchall():
        if location_to_site(row["location"]) != site:
            continue
        item = dict(row)
        item["devices"] = []
        employees.append(item)
    by_user = {employee["user_id"]: employee for employee in employees}
    devices = conn.execute(
        "SELECT * FROM devices WHERE site_name = ? AND ad_excluded = 0 ORDER BY department, serial", (site,)
    ).fetchall()
    for device in devices:
        item = by_user.get(device["ul_id"])
        if item is not None:
            item["devices"].append(device)
    for employee in employees:
        employee["device_count"] = len(employee["devices"])
        employee["eurofins_count"] = sum(
            1 for d in employee["devices"] if (d["asset_owner"] or "") == "Eurofins"
        )
        employee["departments"] = sorted(
            {
                (d["department"] or "").strip()
                for d in employee["devices"]
                if (d["department"] or "").strip()
            }
        )
    stats = {
        "people": len(employees),
        "confirmed": sum(1 for e in employees if e["confirmation_status"] == "已确认"),
        "pending": sum(1 for e in employees if e["confirmation_status"] == "待确认"),
        "question": sum(1 for e in employees if e["confirmation_status"] == "有疑问"),
        "devices": len(devices),
    }
    stats["unconfirmed"] = stats["people"] - stats["confirmed"]
    return {"employees": employees, "devices": devices, "stats": stats}


def hr_site_by_token(conn, token):
    return conn.execute("SELECT * FROM hr_sites WHERE token = ?", (token,)).fetchone()


def lab_site_by_token(conn, token):
    return conn.execute("SELECT * FROM lab_sites WHERE token = ?", (token,)).fetchone()


LAB_RESULT_LABELS = {
    "has_pc": "有独立办公电脑",
    "no_pc": "确认没有独立办公电脑",
    "ledger_error": "台账有误，实际有办公电脑",
    "shared": "该员工没有欧陆的独立办公电脑",
}


def lab_machine_summary(machines):
    parts = []
    for machine in machines:
        text = machine.get("hostname") or machine.get("serial") or ""
        if machine.get("primary"):
            text += "（主力）"
        if text:
            parts.append(text)
    return "、".join(parts) if parts else "—"


def lab_site_rows(conn, site):
    all_rows, _unassociated = allocation_rows(conn)
    allocation = {row["user_id"]: row for row in all_rows}
    employees = [
        employee
        for employee in conn.execute("SELECT * FROM employees ORDER BY name").fetchall()
        if location_to_site(employee["location"]) == site
    ]
    confirmations = {
        row["user_id"]: row
        for row in conn.execute(
            "SELECT * FROM lab_confirmations WHERE site = ?", (site,)
        ).fetchall()
    }
    rows = []
    for employee in employees:
        confirmation = confirmations.get(employee["user_id"])
        saved_machines = []
        if confirmation is not None:
            try:
                saved_machines = json.loads(confirmation["machines"] or "[]")
            except ValueError:
                saved_machines = []
            if not isinstance(saved_machines, list):
                saved_machines = []
        rows.append(
            {
                "employee": employee,
                "allocation": allocation.get(employee["user_id"]),
                "confirmation": confirmation,
                "saved_machines": saved_machines,
            }
        )
    confirmed = sum(
        1
        for row in rows
        if row["confirmation"] is not None
        and not (row["employee"]["is_test"] if "is_test" in row["employee"].keys() else 0)
    )
    official_total = sum(
        1
        for row in rows
        if not (row["employee"]["is_test"] if "is_test" in row["employee"].keys() else 0)
    )
    return rows, official_total, confirmed


def normalize_machine_name(value):
    return " ".join((value or "").split()).casefold()


def pc_record_rows(conn, filters=None):
    filters = filters or {}
    records = conn.execute(
        "SELECT * FROM lab_pc_records ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    software_by_record = defaultdict(list)
    for row in conn.execute(
        "SELECT * FROM lab_pc_software ORDER BY record_id, sort_order, id"
    ).fetchall():
        software_by_record[row["record_id"]].append(dict(row))

    counts = defaultdict(int)
    for record in records:
        key = normalize_machine_name(record["machine_name"])
        if key:
            counts[key] += 1
    duplicate_names = {key: value for key, value in counts.items() if value > 1}

    rows = []
    for record in records:
        item = dict(record)
        item["software"] = software_by_record.get(record["id"], [])
        item["software_count"] = len(item["software"])
        item["duplicate_count"] = counts.get(normalize_machine_name(record["machine_name"]), 1)
        rows.append(item)

    locations = sorted(
        {
            (row["location"] or "").strip()
            for row in records
            if (row["location"] or "").strip()
        }
    )

    q = (filters.get("q") or "").strip().casefold()
    location = (filters.get("location") or "").strip()
    license_type = (filters.get("license_type") or "").strip()
    network_status = (filters.get("network_status") or "").strip()
    site = (filters.get("site") or "").strip()
    filtered = []
    for row in rows:
        if site and (row.get("site") or "") != site:
            continue
        if q:
            haystack = [row["machine_name"], row["owner"], row.get("comment") or ""]
            haystack.extend(item.get("name") or "" for item in row["software"])
            if not any(q in (value or "").casefold() for value in haystack):
                continue
        if location and (row["location"] or "").strip() != location:
            continue
        if license_type:
            if license_type == "__blank__":
                if not any(
                    not (item.get("license_type") or "")
                    for item in row["software"]
                ):
                    continue
            elif not any(
                (item.get("license_type") or "") == license_type
                for item in row["software"]
            ):
                continue
        if network_status:
            if network_status == "__blank__":
                if (row.get("network_status") or ""):
                    continue
            elif (row.get("network_status") or "") != network_status:
                continue
        filtered.append(row)

    duplicate_records = sum(duplicate_names.values())
    total = (
        sum(1 for row in rows if (row.get("site") or "") == site)
        if site
        else len(rows)
    )
    return filtered, locations, total, len(duplicate_names), duplicate_records


def pc_sites():
    return [
        {"name": name, "label": label, "token": db.make_pc_site_token(name)}
        for name, label in config.PC_SITES
    ]


PC_SUGGEST_LIMIT = 50


def pc_stats_data(conn, software_filter=""):
    rows, _locations, total, duplicate_groups, duplicate_records = pc_record_rows(
        conn, {}
    )
    software_total = sum(len(row["software"]) for row in rows)
    comment_pcs = sum(1 for row in rows if (row.get("comment") or "").strip())

    site_counts = Counter()
    site_software = Counter()
    license_counts = Counter()
    network_counts = Counter()
    os_counts = Counter()
    owner_counts = Counter()
    software_stats = {}
    detail = []
    needle = (software_filter or "").strip().casefold()

    for row in rows:
        site = row.get("site") or ""
        site_counts[site] += 1
        site_software[site] += len(row["software"])
        owner = (row["owner"] or "").strip() or "未填"
        owner_counts[owner] += 1
        os_value = (row["os_version"] or "").strip() or "未填"
        os_counts[os_value] += 1
        network_counts[(row.get("network_status") or "").strip()] += 1
        for item in row["software"]:
            license_type = item.get("license_type") or ""
            license_counts[license_type] += 1
            name = (item.get("name") or "").strip()
            if name:
                entry = software_stats.setdefault(
                    name, {"entries": 0, "records": set()}
                )
                entry["entries"] += 1
                entry["records"].add(row["id"])
            if needle and needle in name.casefold():
                detail.append(
                    {
                        "machine_name": row["machine_name"],
                        "site": config.PC_SITE_LABELS.get(site, "未分配站点"),
                        "owner": row["owner"],
                        "name": name or "—",
                        "version": item.get("version") or "",
                        "purpose": item.get("purpose") or "",
                        "vendor": item.get("vendor") or "",
                        "license": config.PC_LICENSE_LABELS.get(
                            license_type, license_type
                        )
                        or "未填",
                        "updated_at": row["updated_at"],
                    }
                )

    def pct(count, base):
        return round(count * 100 / base) if base else 0

    site_rows = []
    for name, label in config.PC_SITES:
        pcs = site_counts.get(name, 0)
        software = site_software.get(name, 0)
        site_rows.append(
            {
                "label": label,
                "pcs": pcs,
                "software": software,
                "avg": f"{software / pcs:.1f}" if pcs else "—",
                "pct": pct(pcs, total),
            }
        )
    if site_counts.get(""):
        pcs = site_counts[""]
        software = site_software.get("", 0)
        site_rows.append(
            {
                "label": "未分配站点",
                "pcs": pcs,
                "software": software,
                "avg": f"{software / pcs:.1f}" if pcs else "—",
                "pct": pct(pcs, total),
            }
        )
    site_count = sum(1 for name, _label in config.PC_SITES if site_counts.get(name))

    license_rows = []
    for key, label in (
        ("perpetual", "永久"),
        ("freeware", "免费"),
        ("subscription", "订阅"),
        ("", "未填"),
    ):
        count = license_counts.get(key, 0)
        license_rows.append(
            {"label": label, "count": count, "pct": pct(count, software_total)}
        )

    os_rows = [
        {
            "label": value,
            "count": count,
            "pct": pct(count, total),
        }
        for value, count in sorted(
            os_counts.items(), key=lambda item: (-item[1], item[0].casefold())
        )
    ]

    network_rows = []
    for key, label in (
        ("LAN", "LAN"),
        ("Internet", "Internet"),
        ("Offline", "Offline"),
        ("", "未填"),
    ):
        count = network_counts.get(key, 0)
        network_rows.append(
            {"label": label, "count": count, "pct": pct(count, total)}
        )

    top_software = sorted(
        software_stats.items(),
        key=lambda item: (-item[1]["entries"], item[0].casefold()),
    )[:10]
    software_rows = [
        {
            "name": name,
            "entries": data["entries"],
            "records": len(data["records"]),
            "pct": pct(data["entries"], software_total),
        }
        for name, data in top_software
    ]

    owner_rows = [
        {
            "name": name,
            "count": count,
            "pct": pct(count, total),
        }
        for name, count in sorted(
            owner_counts.items(), key=lambda item: (-item[1], item[0].casefold())
        )[:10]
    ]

    detail.sort(
        key=lambda item: (
            item["machine_name"].casefold(),
            item["name"].casefold(),
        )
    )
    return {
        "total_pcs": total,
        "software_total": software_total,
        "site_count": site_count,
        "comment_pcs": comment_pcs,
        "duplicate_groups": duplicate_groups,
        "duplicate_records": duplicate_records,
        "sites": site_rows,
        "licenses": license_rows,
        "network": network_rows,
        "os": os_rows,
        "top_software": software_rows,
        "owners": owner_rows,
        "detail": detail,
    }


def pc_software_suggestions(conn):
    rows = conn.execute(
        "SELECT name, version, purpose, vendor FROM lab_pc_software "
        "WHERE TRIM(name) != ''"
    ).fetchall()
    name_counts = Counter()
    per_name = defaultdict(
        lambda: {"version": Counter(), "purpose": Counter(), "vendor": Counter()}
    )
    overall = {"version": Counter(), "purpose": Counter(), "vendor": Counter()}
    for row in rows:
        name = (row["name"] or "").strip()
        if not name:
            continue
        name_counts[name] += 1
        for field in ("version", "purpose", "vendor"):
            value = (row[field] or "").strip()
            if value:
                per_name[name][field][value] += 1
                overall[field][value] += 1

    def top(counter):
        items = [(value, count) for value, count in counter.items() if value]
        items.sort(key=lambda item: (-item[1], item[0].casefold()))
        return [value for value, _ in items[:PC_SUGGEST_LIMIT]]

    names = sorted(
        name_counts, key=lambda value: (-name_counts[value], value.casefold())
    )[:PC_SUGGEST_LIMIT]
    by_name = {
        name: {
            field: top(per_name[name][field])
            for field in ("version", "purpose", "vendor")
        }
        for name in names
    }
    return {
        "names": names,
        "global": {field: top(overall[field]) for field in ("version", "purpose", "vendor")},
        "by_name": by_name,
    }


def pc_site_by_token(token):
    for site in pc_sites():
        if auth.hmac.compare_digest(site["token"], token):
            return site
    return None


def pc_get_record(conn, record_id):
    return conn.execute("SELECT * FROM lab_pc_records WHERE id = ?", (record_id,)).fetchone()


def pc_get_software(conn, record_id):
    return conn.execute(
        "SELECT * FROM lab_pc_software WHERE record_id = ? ORDER BY sort_order, id",
        (record_id,),
    ).fetchall()


def pc_duplicate_count(conn, machine_name, exclude_id=0):
    target = normalize_machine_name(machine_name)
    return sum(
        1
        for row in conn.execute("SELECT id, machine_name FROM lab_pc_records").fetchall()
        if row["id"] != exclude_id
        and normalize_machine_name(row["machine_name"]) == target
    )


def pc_software_summary(software):
    parts = []
    for item in software:
        name = item.get("name") or ""
        if not name:
            continue
        meta = "/".join(
            value
            for value in (
                item.get("version") or "",
                item.get("purpose") or "",
                item.get("vendor") or "",
                config.PC_LICENSE_LABELS.get(
                    item.get("license_type") or "", item.get("license_type") or ""
                ) or "未填",
            )
            if value
        )
        parts.append(name + (f"（{meta}）" if meta else ""))
    return " | ".join(parts)


LAB_ALLOC_STATUS = {
    "assigned": "已分配办公电脑",
    "unassigned": "未分配",
    "nonoffice": "仅持有非办公机",
}


def filter_lab_rows(rows, filters):
    status = filters.get("status", "") or ""
    alloc = filters.get("alloc", "") or ""
    ul_status = filters.get("ul_status", "") or ""
    q = (filters.get("q", "") or "").strip().lower()
    alloc_status = LAB_ALLOC_STATUS.get(alloc)

    result = []
    for item in rows:
        employee = item["employee"]
        confirmation = item["confirmation"]
        allocation = item["allocation"]

        if status == "pending" and confirmation is not None:
            continue
        if status == "confirmed" and confirmation is None:
            continue
        if alloc_status and (allocation["status"] if allocation else "未分配") != alloc_status:
            continue
        current_ul = allocation["ul_status"] if allocation else "none"
        if ul_status == "received" and current_ul not in ("with_machine", "batch_only"):
            continue
        if ul_status == "with_machine" and current_ul != "with_machine":
            continue
        if ul_status == "batch_only" and current_ul != "batch_only":
            continue
        if ul_status == "not_received" and current_ul != "none":
            continue
        if q:
            haystack = " ".join(
                [employee["user_id"], employee["name"], employee["email"]]
            ).lower()
            if q not in haystack:
                continue
        result.append(item)
    return result


SUMMARY_RESULT_LABELS = {
    "has_pc": "有独立电脑",
    "ledger_error": "台账有误，实际有电脑",
    "no_pc": "没有独立办公电脑",
    "shared": "该员工没有欧陆的独立办公电脑",
}

SUMMARY_UL_LABELS = {
    "with_machine": "已发放 · 机器号/序列号",
    "batch_only": "已发放 · 待录机器信息",
    "none": "未发放",
}


def confirmation_summary_data(conn):
    sites = conn.execute("SELECT * FROM lab_sites ORDER BY sort_order, name").fetchall()
    stats = []
    rows = []
    distribution = {"has_pc": 0, "ledger_error": 0, "no_pc": 0, "shared": 0}
    for site in sites:
        site_rows, total, confirmed = lab_site_rows(conn, site["name"])
        label = config.SITE_LABELS.get(site["name"], site["name"])
        stats.append(
            {
                "name": site["name"],
                "label": label,
                "total": total,
                "confirmed": confirmed,
                "pct": round(confirmed * 100 / total) if total else 0,
            }
        )
        for item in site_rows:
            employee = item["employee"]
            if employee["is_test"]:
                continue
            allocation = item["allocation"]
            confirmation = item["confirmation"]
            saved = item["saved_machines"]
            office = allocation["office"] if allocation else []
            result_key = confirmation["result"] if confirmation is not None else ""
            if result_key in distribution:
                distribution[result_key] += 1
            rows.append(
                {
                    "site_name": site["name"],
                    "site_label": label,
                    "name": employee["name"],
                    "user_id": employee["user_id"],
                    "department": (
                        (allocation["department"] if allocation else "")
                        or (employee["department_raw"] or "")
                    ),
                    "ul_batch": (
                        allocation["ul_batch"]
                        if allocation
                        else (employee["ul_batch"] or "")
                    ),
                    "ul_status": allocation["ul_status"] if allocation else "none",
                    "office_text": "、".join(
                        (machine["hostname"] or machine["serial"] or "—")
                        for machine in office
                    ),
                    "confirmed": confirmation is not None,
                    "site_mismatch": bool(confirmation["site_mismatch"])
                    if confirmation is not None
                    else False,
                    "result_key": result_key,
                    "result_label": SUMMARY_RESULT_LABELS.get(result_key, ""),
                    "confirmed_machines": "、".join(
                        (machine.get("hostname") or machine.get("serial") or "")
                        + (
                            "（主力）"
                            if len(saved) > 1 and machine.get("primary")
                            else ""
                        )
                        for machine in (
                            saved
                            if confirmation is not None
                            and result_key in ("has_pc", "ledger_error")
                            else []
                        )
                        if machine.get("hostname") or machine.get("serial")
                    ),
                    "confirmer": confirmation["confirmer"] if confirmation is not None else "",
                    "confirmed_at": confirmation["updated_at"] if confirmation is not None else "",
                    "note": confirmation["note"] if confirmation is not None else "",
                }
            )
    return rows, stats, distribution


def filter_summary(rows, filters):
    site = filters.get("site", "") or ""
    status = filters.get("status", "") or "all"
    ul_status = filters.get("ul_status", "") or "all"
    q = (filters.get("q", "") or "").strip().lower()

    result = []
    for row in rows:
        if site and row["site_name"] != site:
            continue
        if status == "confirmed" and not row["confirmed"]:
            continue
        if status == "unconfirmed" and row["confirmed"]:
            continue
        if ul_status == "received" and row["ul_status"] not in ("with_machine", "batch_only"):
            continue
        if ul_status == "not_received" and row["ul_status"] != "none":
            continue
        if q:
            haystack = " ".join([row["name"], row["user_id"]]).lower()
            if q not in haystack:
                continue
        result.append(row)
    return result


def wave2_people(conn):
    employees = conn.execute("SELECT * FROM employees WHERE is_test = 0 ORDER BY name").fetchall()
    devices = conn.execute(
        "SELECT * FROM devices WHERE ad_excluded = 0 ORDER BY site_name, serial"
    ).fetchall()
    by_user = defaultdict(list)
    for device in devices:
        by_user[device["ul_id"]].append(device)

    rows = []
    for employee in employees:
        owned = by_user.get(employee["user_id"], [])
        eurofins = [d for d in owned if (d["asset_owner"] or "") == "Eurofins"]
        sig_batch = 1 if (employee["ul_batch"] or "") == config.DEFAULT_UL_BATCH else 0
        sig_new = 1 if any((d["ul_new_serial"] or "").strip() for d in owned) else 0
        if sig_batch:
            status = "已拿 UL"
        elif sig_new:
            status = "待确认"
        else:
            status = "尚未拿到"

        departments = []
        for device in owned:
            dept = (device["department"] or "").strip()
            if dept and dept not in departments:
                departments.append(dept)
        site = location_to_site(employee["location"])
        if not site and owned:
            site = owned[0]["site_name"]

        rows.append(
            {
                "user_id": employee["user_id"],
                "name": employee["name"],
                "email": employee["email"],
                "employee_type": employee["employee_type"],
                "manager": employee["manager"],
                "location": employee["location"],
                "site": site,
                "department": "、".join(departments) if departments else "—",
                "departments": departments,
                "devices": owned,
                "eurofins": eurofins,
                "sig_batch": sig_batch,
                "sig_new": sig_new,
                "status": status,
            }
        )
    return rows


def filter_wave2(rows, filters):
    status = filters.get("status", "not_received")
    q = (filters.get("q", "") or "").strip().lower()
    site = filters.get("site", "") or ""
    department = filters.get("department", "") or ""
    result = []
    for row in rows:
        if status == "not_received" and row["status"] != "尚未拿到":
            continue
        if status == "received" and row["status"] != "已拿 UL":
            continue
        if status == "pending" and row["status"] != "待确认":
            continue
        if site and row["site"] != site:
            continue
        if department and department not in row["departments"]:
            continue
        if q:
            haystack = " ".join(
                [row["user_id"], row["name"], row["email"], row["manager"]]
            ).lower()
            if q not in haystack:
                continue
        result.append(row)
    return result


def site_naming_distribution(conn):
    return conn.execute(
        """
        SELECT site_name,
               SUM(CASE WHEN UPPER(TRIM(device_name)) LIKE 'PTCN%' THEN 1 ELSE 0 END) AS ptcn,
               SUM(CASE WHEN UPPER(TRIM(device_name)) GLOB 'I[0-9]*' THEN 1 ELSE 0 END) AS i_count,
               SUM(CASE WHEN UPPER(TRIM(device_name)) GLOB 'O[0-9]*' THEN 1 ELSE 0 END) AS o_count,
               COUNT(*) AS total
        FROM devices
        GROUP BY site_name
        ORDER BY site_name
        """
    ).fetchall()


def location_to_site(location: str) -> str:
    text = location or ""
    if "Chenhang" in text:
        return "上海 ( 陈行公路2168)"
    if "Jintang" in text:
        return "Shanghai ( Jintang)"
    if "Shenzhen" in text:
        return "Shenzhen (Dabao)"
    return text


def name_norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _pinyin_token(token: str) -> str:
    for old, new in (("sh", "s"), ("zh", "z"), ("ch", "c")):
        token = token.replace(old, new)
    token = token.replace("x", "s").replace("q", "c").replace("v", "u")
    # Common romanization variants for the same Chinese surname.
    return {"lee": "li"}.get(token, token)


def name_keys(value: str, variant: bool = False) -> set:
    """Match keys: ignore case/space/hyphen, and support first/last order swap."""
    tokens = [token for token in name_norm(value).split() if token]
    if not tokens:
        return set()
    if variant:
        tokens = [_pinyin_token(token) for token in tokens]
    return {"".join(tokens), "".join(sorted(tokens))}


def allocation_machine_key(serial: str, hostname: str) -> str:
    serial = (serial or "").strip().upper()
    if serial:
        return serial
    hostname = (hostname or "").strip().upper()
    return ("HOST:" + hostname) if hostname else ""


@lru_cache(maxsize=1)
def load_ad_export():
    try:
        with open(AD_EXPORT_PATH, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return []
    rows = payload.get("rows", []) if isinstance(payload, dict) else payload
    return [row for row in rows if isinstance(row, dict)]


def _ad_rank(row):
    return (
        1 if (row.get("location") or "") in AD_LOCATION_SITES else 0,
        1 if str(row.get("considered_active") or "") == "1" else 0,
        1 if (row.get("deployment_state") or "") == "Live" else 0,
    )


def allocation_rows(conn, include_inactive=False):
    """Merge AD export and ledger office PCs by serial; one row per employee.

    Personnel attribution prefers the 284 roster: an AD user name that matches
    exactly one roster person assigns the machine, regardless of cost-bearing
    business line. Ambiguous name matches are left unassociated. Manual
    overrides always win over automatic matching.
    """
    devices = conn.execute("SELECT * FROM devices ORDER BY site_name, serial").fetchall()
    employees = conn.execute("SELECT * FROM employees ORDER BY name").fetchall()
    by_uid = {employee["user_id"]: employee for employee in employees}
    confirmed_pairs = {
        (row["site"], row["user_id"])
        for row in conn.execute("SELECT site, user_id FROM lab_confirmations").fetchall()
    }

    override_rows = conn.execute("SELECT * FROM allocation_overrides").fetchall()
    overrides = {row["machine_key"]: row for row in override_rows}
    override_by_host = {}
    for row in override_rows:
        host = (row["hostname"] or "").strip().upper()
        if host:
            override_by_host[host] = row

    exact = defaultdict(list)
    variant = defaultdict(list)
    for employee in employees:
        for key in name_keys(employee["name"]):
            exact[key].append(employee)
        for key in name_keys(employee["name"], variant=True):
            variant[key].append(employee)

    def match_name(value):
        for index, is_variant in ((exact, False), (variant, True)):
            found = {}
            for key in name_keys(value, variant=is_variant):
                for employee in index.get(key, []):
                    found[employee["user_id"]] = employee
            if found:
                return list(found.values())
        return []

    ad_by_serial = {}
    for row in load_ad_export():
        serial = (row.get("serial") or "").strip().upper()
        if not serial:
            continue
        current = ad_by_serial.get(serial)
        if current is None or _ad_rank(row) > _ad_rank(current):
            ad_by_serial[serial] = row

    led_by_serial = {str(device["serial"]).strip().upper(): device for device in devices}
    ul_owned_serials = set()
    ul_device_serials = set()
    for device in devices:
        if (device["asset_owner"] or "").strip() == "UL":
            serial = str(device["serial"]).strip().upper()
            if serial:
                ul_owned_serials.add(serial)
                ul_device_serials.add(serial)
        new_serial = (device["ul_new_serial"] or "").strip().upper()
        if new_serial:
            ul_owned_serials.add(new_serial)

    office_serials = {
        serial
        for serial in ad_by_serial
        if serial not in ul_owned_serials
        and site_from_hostname(ad_by_serial[serial].get("hostname"))
    }
    for device in devices:
        serial = str(device["serial"]).strip().upper()
        if serial in ul_owned_serials or serial in ad_by_serial:
            continue
        if site_from_hostname(device["device_name"]):
            office_serials.add(serial)
    for row in override_rows:
        serial = (row["serial"] or "").strip().upper()
        if not serial or serial in ul_owned_serials or serial in office_serials:
            continue
        if site_from_hostname(row["hostname"]):
            office_serials.add(serial)

    machines = []
    for serial in office_serials:
        led = led_by_serial.get(serial)
        ad = ad_by_serial.get(serial)

        site = ""
        if ad is not None:
            site = site_from_hostname(ad.get("hostname")) or ""
        if not site and led is not None:
            site = site_from_hostname(led["device_name"]) or ""

        led_status = (led["device_status"] or "").strip() if led is not None else ""
        ad_status = (ad.get("deployment_state") or "").strip() if ad is not None else ""
        machine = {
            "serial": serial,
            "hostname": (ad.get("hostname") or "").strip() if ad is not None else "",
            "source": "两边一致" if (ad is not None and led is not None) else ("AD导出" if ad is not None else "旧台账"),
            "site": site,
            "status": led_status or ad_status,
            "department": (led["department"] or "").strip() if led is not None else "",
            "ad_user": (ad.get("user_name") or "").strip() if ad is not None else "",
            "in_ledger": led is not None,
            "ad_state": (ad.get("deployment_state") or "").strip() if ad is not None else "",
            "ad_os": (ad.get("os") or "").strip() if ad is not None else "",
            "pending_reason": "",
            "manual": False,
            "manual_note": "",
        }
        machine["excluded"] = (
            machine["ad_state"] == "Inactive"
            and machine["ad_os"].lower().startswith("windows 10")
        )
        if not machine["hostname"] and led is not None:
            machine["hostname"] = led["device_name"]
        machine["key"] = allocation_machine_key(machine["serial"], machine["hostname"])

        candidates = []
        if machine["ad_user"] and site:
            candidates = [
                employee
                for employee in match_name(machine["ad_user"])
                if location_to_site(employee["location"]) == site
            ]
        ad_uid = candidates[0]["user_id"] if len(candidates) == 1 else None
        led_uid = (led["ul_id"] or "").strip() if led is not None else ""
        if led_uid:
            led_employee = by_uid.get(led_uid)
            led_uid = (
                led_uid
                if led_employee is not None
                and location_to_site(led_employee["location"]) == site
                else None
            )

        if len(candidates) > 1:
            machine["pending_reason"] = "姓名匹配歧义：" + " / ".join(c["name"] for c in candidates)
            machine["auto_owner"] = None
        else:
            machine["auto_owner"] = ad_uid or led_uid
        machines.append(machine)

    matched_overrides = set()
    for machine in machines:
        override = overrides.get(allocation_machine_key(machine["serial"], ""))
        if override is None and machine["hostname"]:
            override = override_by_host.get(machine["hostname"].strip().upper())
        if override is None:
            machine["owner"] = machine["auto_owner"]
            continue
        matched_overrides.add(override["machine_key"])
        machine["manual"] = True
        machine["manual_note"] = override["note"] or ""
        owner = override["employee_user_id"]
        if owner in by_uid and location_to_site(by_uid[owner]["location"]) == machine["site"]:
            machine["owner"] = owner
        else:
            machine["owner"] = None
            machine["pending_reason"] = (
                "手工指派与站点不一致" if owner in by_uid else "已手工取消关联"
            )

    for key, override in overrides.items():
        if key in matched_overrides:
            continue
        owner = override["employee_user_id"]
        if owner not in by_uid:
            continue
        employee = by_uid[owner]
        site = site_from_hostname(override["hostname"])
        if not site:
            continue
        site_matches = location_to_site(employee["location"]) == site
        machines.append(
            {
                "serial": override["serial"] or "",
                "hostname": override["hostname"] or ("手工补录 " + (override["serial"] or "")),
                "source": "手工指派",
                "site": site,
                "status": "",
                "department": "",
                "ad_user": "",
                "in_ledger": False,
                "ad_state": "",
                "ad_os": "",
                "excluded": False,
                "pending_reason": "" if site_matches else "手工指派与站点不一致",
                "auto_owner": None,
                "owner": owner if site_matches else None,
                "manual": True,
                "manual_note": override["note"] or "",
                "key": key,
            }
        )

    assigned = defaultdict(list)
    unassociated = []
    for machine in machines:
        if not include_inactive and machine["excluded"] and not machine["manual"]:
            continue
        owner = machine.get("owner")
        if owner:
            assigned[owner].append(machine)
        elif (
            machine["pending_reason"]
            or machine["site"] in AD_LOCATION_SITES.values()
            or machine["manual"]
        ):
            unassociated.append(machine)

    devices_by_uid = defaultdict(list)
    for device in devices:
        uid = (device["ul_id"] or "").strip()
        if uid:
            devices_by_uid[uid].append(device)

    rows = []
    for employee in employees:
        uid = employee["user_id"]
        machines = assigned.get(uid, [])
        owned = devices_by_uid.get(uid, [])
        non_office = [
            device
            for device in owned
            if str(device["serial"]).strip().upper() not in office_serials
            and str(device["serial"]).strip().upper() not in ul_device_serials
        ]

        departments = []
        for machine in machines:
            dept = machine["department"]
            if dept and dept not in departments:
                departments.append(dept)
        for device in non_office:
            dept = (device["department"] or "").strip()
            if dept and dept not in departments:
                departments.append(dept)

        ul_devices = []
        seen_ul = set()
        for device in owned:
            device_serial = str(device["serial"]).strip().upper()
            if (device["asset_owner"] or "").strip() == "UL":
                key = device_serial or (device["device_name"] or "")
                if key and key not in seen_ul:
                    seen_ul.add(key)
                    ul_devices.append(
                        {
                            "name": (device["device_name"] or "").strip(),
                            "serial": device_serial,
                            "source": "设备台账 UL",
                        }
                    )
            new_serial = (device["ul_new_serial"] or "").strip()
            if new_serial and new_serial.upper() not in seen_ul:
                seen_ul.add(new_serial.upper())
                ul_devices.append(
                    {
                        "name": "",
                        "serial": new_serial,
                        "source": "ul_new_serial",
                    }
                )

        ul_serials = [item["serial"] for item in ul_devices if item["serial"]]
        batch = (employee["ul_batch"] or "").strip()
        ul_received = bool(batch) or bool(ul_devices)
        if ul_devices:
            ul_status = "with_machine"
        elif batch:
            ul_status = "batch_only"
        else:
            ul_status = "none"

        if machines:
            status = "已分配办公电脑"
        elif non_office:
            status = "仅持有非办公机"
        else:
            status = "未分配"

        site = location_to_site(employee["location"])
        if not site and owned:
            site = owned[0]["site_name"]

        rows.append(
            {
                "user_id": uid,
                "name": employee["name"],
                "email": employee["email"],
                "site": site,
                "location": employee["location"],
                "department": "、".join(departments) if departments else "",
                "departments": departments,
                "ul_batch": batch,
                "office": machines,
                "non_office": non_office,
                "owned": owned,
                "ul_received": ul_received,
                "ul_status": ul_status,
                "ul_serials": ul_serials,
                "ul_devices": ul_devices,
                "status": status,
                "is_test": bool(employee["is_test"]) if "is_test" in employee.keys() else False,
                "lab_confirmed": (site, uid) in confirmed_pairs,
            }
        )

    unassociated.sort(key=lambda item: (item["site"], item["hostname"], item["serial"]))
    return rows, unassociated


def filter_allocation(rows, filters):
    status = filters.get("status", "") or "all"
    ul_status = filters.get("ul_status", "") or "all"
    confirm = filters.get("confirm", "") or "all"
    q = (filters.get("q", "") or "").strip().lower()
    site = filters.get("site", "") or ""
    department = filters.get("department", "") or ""
    batch = filters.get("ul_batch", "") or ""

    result = []
    for row in rows:
        if status == "assigned" and row["status"] != "已分配办公电脑":
            continue
        if status == "unassigned" and row["status"] != "未分配":
            continue
        if status == "nonoffice" and row["status"] != "仅持有非办公机":
            continue
        if ul_status == "received" and row["ul_status"] not in ("with_machine", "batch_only"):
            continue
        if ul_status == "with_machine" and row["ul_status"] != "with_machine":
            continue
        if ul_status == "batch_only" and row["ul_status"] != "batch_only":
            continue
        if ul_status == "not_received" and row["ul_status"] != "none":
            continue
        if confirm == "confirmed" and not row.get("lab_confirmed"):
            continue
        if confirm == "unconfirmed" and row.get("lab_confirmed"):
            continue
        if site and row["site"] != site:
            continue
        if department and department not in row["departments"]:
            continue
        if batch:
            if batch == "__blank__":
                if row["ul_batch"]:
                    continue
            elif row["ul_batch"] != batch:
                continue
        if q:
            haystack = " ".join(
                [row["user_id"], row["name"], row["email"]]
            ).lower()
            if q not in haystack:
                continue
        result.append(row)
    return result


def wave0_data(conn):
    batch = config.DEFAULT_UL_BATCH
    people = conn.execute(
        "SELECT COUNT(*) AS c FROM employees WHERE ul_batch = ?", (batch,)
    ).fetchone()["c"]
    with_device = conn.execute(
        "SELECT COUNT(DISTINCT e.user_id) AS c FROM employees e "
        "JOIN devices d ON d.ul_id = e.user_id WHERE e.ul_batch = ? AND d.ad_excluded = 0",
        (batch,),
    ).fetchone()["c"]
    devices = conn.execute(
        "SELECT COUNT(*) AS c FROM devices d JOIN employees e ON e.user_id = d.ul_id "
        "WHERE e.ul_batch = ? AND d.asset_owner = 'Eurofins' AND d.ad_excluded = 0",
        (batch,),
    ).fetchone()["c"]
    unprocessed = conn.execute(
        "SELECT COUNT(*) AS c FROM devices d JOIN employees e ON e.user_id = d.ul_id "
        "WHERE e.ul_batch = ? AND d.asset_owner = 'Eurofins' AND d.device_status != '已 retire' AND d.ad_excluded = 0",
        (batch,),
    ).fetchone()["c"]

    dept_rows = conn.execute(
        """
        SELECT CASE WHEN d.department IS NULL OR d.department = '' THEN ? ELSE d.department END AS department,
               COUNT(DISTINCT e.user_id) AS people,
               COUNT(d.id) AS devices,
               SUM(CASE WHEN d.device_status = '已 retire' THEN 1 ELSE 0 END) AS processed,
               SUM(CASE WHEN d.device_status != '已 retire' THEN 1 ELSE 0 END) AS unprocessed
        FROM devices d JOIN employees e ON e.user_id = d.ul_id
        WHERE e.ul_batch = ? AND d.asset_owner = 'Eurofins' AND d.ad_excluded = 0
        GROUP BY department
        ORDER BY unprocessed DESC, department
        """,
        (config.UNASSIGNED_DEPARTMENT, batch),
    ).fetchall()

    roster_site = {}
    for row in conn.execute(
        "SELECT location, COUNT(*) AS people FROM employees WHERE ul_batch = ? GROUP BY location",
        (batch,),
    ).fetchall():
        site = location_to_site(row["location"])
        roster_site[site] = roster_site.get(site, 0) + row["people"]

    missing_by_site = {}
    for row in conn.execute(
        """
        SELECT e.location, COUNT(*) AS people
        FROM employees e
        WHERE e.ul_batch = ?
          AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.ul_id = e.user_id AND d.ad_excluded = 0)
        GROUP BY e.location
        """,
        (batch,),
    ).fetchall():
        site = location_to_site(row["location"])
        missing_by_site[site] = missing_by_site.get(site, 0) + row["people"]

    site_rows = []
    for row in conn.execute(
        "SELECT site_name, COUNT(*) AS stock FROM devices WHERE ad_excluded=0 GROUP BY site_name ORDER BY site_name"
    ).fetchall():
        site = row["site_name"]
        wave_devices = conn.execute(
            "SELECT COUNT(*) AS c FROM devices d JOIN employees e ON e.user_id = d.ul_id "
            "WHERE e.ul_batch = ? AND d.site_name = ? AND d.asset_owner = 'Eurofins' AND d.ad_excluded = 0",
            (batch, site),
        ).fetchone()["c"]
        site_rows.append(
            {
                "site_name": site,
                "roster_people": roster_site.get(site, 0),
                "stock": row["stock"],
                "not_replaced": conn.execute(
                    "SELECT COUNT(*) AS c FROM devices WHERE site_name = ? AND replacement_status = '未更换' AND ad_excluded = 0",
                    (site,),
                ).fetchone()["c"],
                "wave_devices": wave_devices,
                "missing_people": missing_by_site.get(site, 0),
            }
        )

    missing = conn.execute(
        """
        SELECT e.* FROM employees e
        WHERE e.ul_batch = ?
          AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.ul_id = e.user_id)
        ORDER BY e.location, e.name
        """,
        (batch,),
    ).fetchall()

    return {
        "batch": batch,
        "people": people,
        "with_device": with_device,
        "missing": people - with_device,
        "devices": devices,
        "processed": devices - unprocessed,
        "unprocessed": unprocessed,
        "dept_rows": dept_rows,
        "site_rows": site_rows,
        "missing_rows": missing,
    }


def software_counts(conn, serials):
    if not serials:
        return {}
    placeholders = ",".join("?" for _ in serials)
    rows = conn.execute(
        f"SELECT device_serial, COUNT(*) AS c FROM software WHERE device_serial IN ({placeholders}) GROUP BY device_serial",
        list(serials),
    ).fetchall()
    return {row["device_serial"]: row["c"] for row in rows}


def summary_data(conn):
    total = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0").fetchone()["c"]
    laptop = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND device_category='笔记本'").fetchone()["c"]
    desktop = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND device_category='台式机'").fetchone()["c"]
    shared = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND is_shared=1").fetchone()["c"]
    not_replaced = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND replacement_status='未更换'").fetchone()["c"]
    software_total = conn.execute("SELECT COUNT(*) AS c FROM software").fetchone()["c"]
    owner_filled = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND asset_owner != ''").fetchone()["c"]
    status_filled = conn.execute("SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND device_status != ''").fetchone()["c"]
    domain_confirmed = conn.execute(
        "SELECT COUNT(*) AS c FROM devices WHERE ad_excluded=0 AND eurofins_domain IN ('是','否')"
    ).fetchone()["c"]
    roster_total = conn.execute("SELECT COUNT(*) AS c FROM employees WHERE is_test = 0").fetchone()["c"]
    roster_matched = conn.execute(
        "SELECT COUNT(DISTINCT d.ul_id) AS c FROM devices d JOIN employees e ON e.user_id=d.ul_id WHERE d.ad_excluded=0 AND d.ul_id != ''"
    ).fetchone()["c"]
    devices_unmatched = conn.execute(
        "SELECT COUNT(*) AS c FROM devices d LEFT JOIN employees e ON e.user_id=d.ul_id "
        "WHERE d.ad_excluded=0 AND d.ul_id != '' AND e.user_id IS NULL"
    ).fetchone()["c"]
    employees_no_device = conn.execute(
        "SELECT COUNT(*) AS c FROM employees e LEFT JOIN devices d ON d.ul_id=e.user_id AND d.ad_excluded=0 WHERE e.is_test = 0 AND d.id IS NULL"
    ).fetchone()["c"]
    return {
        "total": total,
        "laptop": laptop,
        "desktop": desktop,
        "shared": shared,
        "not_replaced": not_replaced,
        "software_total": software_total,
        "owner_filled": owner_filled,
        "status_filled": status_filled,
        "domain_confirmed": domain_confirmed,
        "roster_total": roster_total,
        "roster_matched": roster_matched,
        "devices_unmatched": devices_unmatched,
        "employees_no_device": employees_no_device,
    }


def grouped(conn, column):
    return conn.execute(
        f"SELECT {column} AS value, COUNT(*) AS count FROM devices "
        f"WHERE ad_excluded=0 AND device_category IN ('笔记本','台式机') GROUP BY {column} ORDER BY count DESC"
    ).fetchall()


class Handler(BaseHTTPRequestHandler):
    server_version = "EEInventory/1.0"
    protocol_version = "HTTP/1.1"
    url_prefix = config.URL_PREFIX

    # ---------- plumbing ----------
    def _prefix(self):
        header = normalize_url_prefix(
            (self.headers.get("X-Forwarded-Prefix") or "").split(",")[0]
        )
        return header or normalize_url_prefix(getattr(self, "url_prefix", ""))

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _dispatch(self, method):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
        self.query = query
        self.form = {}
        self.form_lists = {}
        self.cookie_needed = False
        self.extra_cookies = []

        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        raw_cookie = cookie["sid"].value if "sid" in cookie else None
        self.session = auth.parse_session(raw_cookie)
        if not self.session:
            self.session = auth.new_session()
            self.cookie_needed = True

        conn = db.connect()
        try:
            if method == "POST":
                self.form = self._read_form()
                if not auth.hmac.compare_digest(
                    str(self.form.get("_csrf", "")), str(self.session.get("csrf", ""))
                ):
                    self._html(403, html.error_page(403, "表单已过期，请刷新页面后重试。", self.session))
                    return
            self._route(method, path, conn)
        except Exception:
            traceback.print_exc()
            self._html(500, html.error_page(500, "服务器内部错误，请稍后重试。", self.session))
        finally:
            conn.close()

    def _read_form(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 1024 * 1024:
            return {}
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        self.form_lists = parse_qs(body, keep_blank_values=True)
        return {k: v[0] for k, v in self.form_lists.items()}

    def _set_session(self, payload):
        payload["exp"] = auth_new_expiry()
        self.session = payload
        self.cookie_needed = True

    def _send(self, status, content_type, data, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")
        if self.cookie_needed:
            cookie = auth.sign_session(self.session)
            self.send_header(
                "Set-Cookie",
                f"sid={cookie}; Path={self._prefix()}/; HttpOnly; SameSite=Lax; Max-Age={auth.session_expiry_seconds()}",
            )
        for cookie_header in self.extra_cookies:
            self.send_header("Set-Cookie", cookie_header)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _html(self, status, text):
        self._send(status, "text/html; charset=utf-8", text.encode("utf-8"))

    def _redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        if self.cookie_needed:
            cookie = auth.sign_session(self.session)
            self.send_header(
                "Set-Cookie",
                f"sid={cookie}; Path={self._prefix()}/; HttpOnly; SameSite=Lax; Max-Age={auth.session_expiry_seconds()}",
            )
        for cookie_header in self.extra_cookies:
            self.send_header("Set-Cookie", cookie_header)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, payload, status=200):
        self._send(status, "application/json; charset=utf-8", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    # ---------- auth ----------
    def _is_admin(self):
        return self.session.get("role") == "admin"

    def _require_admin(self, path):
        if self._is_admin():
            return True
        self._redirect("/login?next=" + quote(path))
        return False

    def _actor(self):
        return self.session.get("actor") or ("管理员" if self._is_admin() else "未命名操作人")

    def _home_for_session(self):
        if self._is_admin():
            return "/summary"
        return "/login"

    # ---------- routing ----------
    def _route(self, method, path, conn):
        if method == "GET" and path == "/healthz":
            count = conn.execute("SELECT COUNT(*) AS c FROM devices").fetchone()["c"]
            return self._json({"status": "ok", "devices": count, "time": db.now_str()})
        if method == "GET" and path == "/static/style.css":
            return self._send(200, "text/css; charset=utf-8", CSS_BYTES, {"Cache-Control": "public, max-age=3600"})
        if method == "GET" and path == "/favicon.ico":
            return self._send(204, "image/x-icon", b"")
        if method == "GET" and path == "/robots.txt":
            return self._send(200, "text/plain; charset=utf-8", b"User-agent: *\nDisallow: /\n")

        allowed_paths = {
            "/",
            "/login",
            "/logout",
            "/summary",
            "/summary/export.csv",
            "/lab",
            "/pc-admin",
            "/pc-admin/export.csv",
            "/pc-stats",
        }
        if path not in allowed_paths and not re.fullmatch(
            r"/lab/[a-f0-9]{16}(?:/operator|/save|/revoke|/export\.csv)?", path
        ) and not re.fullmatch(
            r"/pc/[a-f0-9]{16}(?:/operator|/save|/delete|/new|/edit/\d+)?", path
        ):
            return self._html(404, html.error_page(404, "页面已下线。", self.session))

        if path == "/":
            return self._redirect(self._home_for_session())
        if path == "/login":
            if method == "GET":
                if self._is_admin():
                    return self._redirect("/summary")
                return self._html(200, html.login_page(self.query.get("next", "/summary"), "", self.session))
            return self._post_login(conn)
        if path == "/logout":
            self.session = auth.new_session()
            self.cookie_needed = True
            return self._redirect("/login")
        if path == "/summary":
            if not self._require_admin(path):
                return
            return self._summary(conn)
        if path == "/summary/export.csv":
            if not self._require_admin(path):
                return
            return self._summary_export(conn)
        if path == "/dashboard":
            if not self._require_admin(path):
                return
            return self._dashboard(conn)
        if path == "/devices":
            if not self._require_admin(path):
                return
            return self._devices(conn)
        if path == "/departments":
            if not self._require_admin(path):
                return
            return self._departments(conn)
        if path == "/employees":
            if not self._require_admin(path):
                return
            return self._employees(conn)
        if path == "/audit":
            if not self._require_admin(path):
                return
            return self._audit(conn)
        if path == "/wave0":
            if not self._require_admin(path):
                return
            return self._wave0(conn)
        if path == "/wave2":
            if not self._require_admin(path):
                return
            return self._wave2(conn)
        if path == "/wave2/export.csv":
            if not self._require_admin(path):
                return
            return self._wave2_export(conn)
        if path == "/allocation":
            if not self._require_admin(path):
                return
            return self._allocation(conn)
        if path == "/allocation/export.csv":
            if not self._require_admin(path):
                return
            return self._allocation_export(conn)
        if path == "/allocation/assign" and method == "POST":
            if not self._require_admin(path):
                return
            return self._allocation_assign(conn)
        if path == "/allocation/unassign" and method == "POST":
            if not self._require_admin(path):
                return
            return self._allocation_unassign(conn)
        if path == "/allocation/reset" and method == "POST":
            if not self._require_admin(path):
                return
            return self._allocation_reset(conn)
        if path == "/hr":
            if not self._require_admin(path):
                return
            return self._hr_admin(conn)

        match = re.fullmatch(r"/hr/([a-f0-9]{16})", path)
        if match:
            if method == "GET":
                return self._hr_home(conn, match.group(1))
            return self._html(404, html.error_page(404, "页面不存在。", self.session))

        match = re.fullmatch(r"/hr/([a-f0-9]{16})/login", path)
        if match and method == "POST":
            return self._post_hr_login(conn, match.group(1))

        match = re.fullmatch(r"/hr/([a-f0-9]{16})/employee/([^/]+)", path)
        if match and method == "GET":
            return self._hr_employee(conn, match.group(1), match.group(2))

        match = re.fullmatch(r"/hr/([a-f0-9]{16})/employee/([^/]+)/update", path)
        if match and method == "POST":
            return self._hr_employee_update(conn, match.group(1), match.group(2))

        if path == "/lab":
            if not self._require_admin(path):
                return
            return self._lab_admin(conn)

        match = re.fullmatch(r"/lab/([a-f0-9]{16})", path)
        if match and method == "GET":
            return self._lab_site(conn, match.group(1))

        match = re.fullmatch(r"/lab/([a-f0-9]{16})/operator", path)
        if match:
            if method == "GET":
                return self._lab_operator_page(conn, match.group(1))
            return self._lab_operator_save(conn, match.group(1))

        match = re.fullmatch(r"/lab/([a-f0-9]{16})/save", path)
        if match and method == "POST":
            return self._lab_save(conn, match.group(1))

        match = re.fullmatch(r"/lab/([a-f0-9]{16})/revoke", path)
        if match and method == "POST":
            return self._lab_revoke(conn, match.group(1))

        match = re.fullmatch(r"/lab/([a-f0-9]{16})/export.csv", path)
        if match and method == "GET":
            return self._lab_export(conn, match.group(1))

        if path == "/pc-admin":
            if not self._require_admin(path):
                return
            return self._pc_admin(conn)

        if path == "/pc-admin/export.csv":
            if not self._require_admin(path):
                return
            return self._pc_admin_export(conn)

        if path == "/pc-stats":
            if not self._require_admin(path):
                return
            return self._pc_stats(conn)

        match = re.fullmatch(r"/pc/([a-f0-9]{16})", path)
        if match and method == "GET":
            return self._pc_collect(conn, match.group(1))

        match = re.fullmatch(r"/pc/([a-f0-9]{16})/new", path)
        if match and method == "GET":
            return self._pc_form(conn, match.group(1))

        match = re.fullmatch(r"/pc/([a-f0-9]{16})/edit/(\d+)", path)
        if match and method == "GET":
            return self._pc_form(conn, match.group(1), int(match.group(2)))

        match = re.fullmatch(r"/pc/([a-f0-9]{16})/operator", path)
        if match:
            if method == "GET":
                return self._pc_operator_page(conn, match.group(1))
            return self._pc_operator_save(conn, match.group(1))

        match = re.fullmatch(r"/pc/([a-f0-9]{16})/save", path)
        if match and method == "POST":
            return self._pc_save(conn, match.group(1))

        match = re.fullmatch(r"/pc/([a-f0-9]{16})/delete", path)
        if match and method == "POST":
            return self._pc_delete(conn, match.group(1))

        match = re.fullmatch(r"/dept/([a-f0-9]{16})", path)
        if match:
            if method == "GET":
                return self._department_home(conn, match.group(1))
            return self._html(404, html.error_page(404, "页面不存在。", self.session))

        match = re.fullmatch(r"/dept/([a-f0-9]{16})/login", path)
        if match and method == "POST":
            return self._post_dept_login(conn, match.group(1))

        match = re.fullmatch(r"/device/([^/]+)", path)
        if match and method == "GET":
            return self._device_detail(conn, match.group(1))

        match = re.fullmatch(r"/device/([^/]+)/update", path)
        if match and method == "POST":
            return self._device_update(conn, match.group(1))

        match = re.fullmatch(r"/device/([^/]+)/software", path)
        if match and method == "POST":
            return self._software_add(conn, match.group(1))

        match = re.fullmatch(r"/device/([^/]+)/software/(\d+)/delete", path)
        if match and method == "POST":
            return self._software_delete(conn, match.group(1), int(match.group(2)))

        return self._html(404, html.error_page(404, "页面不存在。", self.session))

    # ---------- handlers ----------
    def _post_login(self, conn):
        password = self.form.get("password", "")
        actor = (self.form.get("actor", "") or "").strip()[:60]
        next_url = safe_path(self.form.get("next", ""), "/summary")
        if not (next_url == "/summary" or next_url.startswith("/summary?")):
            next_url = "/summary"
        if not actor or not auth.check_password(password):
            return self._html(
                401,
                html.login_page(next_url, "口令或操作人姓名不正确。" if actor else "请填写操作人姓名。", self.session),
            )
        self._set_session(
            {
                "role": "admin",
                "actor": actor,
                "csrf": self.session.get("csrf", auth.new_session()["csrf"]),
                "exp": 0,
            }
        )
        return self._redirect(next_url)

    def _post_dept_login(self, conn, token):
        row = conn.execute("SELECT name FROM departments WHERE token = ?", (token,)).fetchone()
        if not row:
            return self._html(404, html.error_page(404, "部门链接无效。", self.session))
        dept_name = row["name"]
        password = self.form.get("password", "")
        actor = (self.form.get("actor", "") or "").strip()[:60]
        if not actor or not auth.check_password(password):
            return self._html(
                401,
                html.dept_login_page(dept_name, token, "口令或操作人姓名不正确。" if actor else "请填写操作人姓名。", self.session),
            )
        self._set_session(
            {
                "role": "dept",
                "dept": dept_name,
                "token": token,
                "actor": actor,
                "csrf": self.session.get("csrf", auth.new_session()["csrf"]),
                "exp": 0,
            }
        )
        return self._redirect(f"/dept/{token}")

    def _dashboard(self, conn):
        summary = summary_data(conn)
        wave = wave0_data(conn)
        audit_rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 10").fetchall()
        meta = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta").fetchall()}
        self._html(
            200,
            html.dashboard_page(
                summary,
                wave,
                grouped(conn, "site_name"),
                grouped(conn, "department"),
                grouped(conn, "device_status"),
                grouped(conn, "asset_owner"),
                grouped(conn, "eurofins_domain"),
                site_naming_distribution(conn),
                audit_rows,
                meta,
            ),
        )

    def _devices(self, conn):
        filters = filters_from_query(self.query)
        filters["page"] = self.query.get("page", "1")
        where, params = build_where(filters)
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM devices d LEFT JOIN employees e ON e.user_id=d.ul_id WHERE {where}",
            params,
        ).fetchone()["c"]
        pages = max(1, (total + config.PAGE_SIZE - 1) // config.PAGE_SIZE)
        try:
            page = max(1, min(pages, int(filters["page"])))
        except ValueError:
            page = 1
        rows = conn.execute(
            f"SELECT d.*, e.ul_batch AS ul_batch, e.wave_flag AS wave_flag "
            f"FROM devices d LEFT JOIN employees e ON e.user_id=d.ul_id WHERE {where} "
            f"ORDER BY d.site_name, d.department, d.serial LIMIT ? OFFSET ?",
            params + [config.PAGE_SIZE, (page - 1) * config.PAGE_SIZE],
        ).fetchall()
        self._html(
            200,
            html.devices_page(
                rows,
                total,
                page,
                pages,
                filters,
                "",
                distinct_options(conn, "site_name"),
                department_options(conn),
                distinct_options(conn, "device_type"),
                subtitle="Laptop & Desktop inventory · 默认排除 AD Inactive + Windows 10",
                software_counts=software_counts(conn, [row["serial"] for row in rows]),
                batch_options=batch_options(conn, include_blank=True),
            ),
        )

    def _department_home(self, conn, token):
        row = conn.execute("SELECT name FROM departments WHERE token = ?", (token,)).fetchone()
        if not row:
            return self._html(404, html.error_page(404, "部门链接无效。", self.session))
        dept_name = row["name"]
        is_admin = self._is_admin()
        authorized = is_admin or (
            self.session.get("role") == "dept" and self.session.get("token") == token
        )
        if not authorized:
            return self._html(200, html.dept_login_page(dept_name, token, "", self.session))

        filters = filters_from_query(self.query)
        filters["page"] = self.query.get("page", "1")
        where, params = build_where(filters, scope_department=dept_name)
        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM devices d LEFT JOIN employees e ON e.user_id=d.ul_id WHERE {where}",
            params,
        ).fetchone()["c"]
        pages = max(1, (total + config.PAGE_SIZE - 1) // config.PAGE_SIZE)
        try:
            page = max(1, min(pages, int(filters["page"])))
        except ValueError:
            page = 1
        rows = conn.execute(
            f"SELECT d.*, e.ul_batch AS ul_batch, e.wave_flag AS wave_flag "
            f"FROM devices d LEFT JOIN employees e ON e.user_id=d.ul_id WHERE {where} "
            f"ORDER BY d.site_name, d.serial LIMIT ? OFFSET ?",
            params + [config.PAGE_SIZE, (page - 1) * config.PAGE_SIZE],
        ).fetchall()
        dept_where, dept_params = build_where({}, scope_department=dept_name)
        stats = {
            "owner_filled": conn.execute(
                f"SELECT COUNT(*) AS c FROM devices d WHERE {dept_where} AND d.asset_owner != ''", dept_params
            ).fetchone()["c"],
            "status_filled": conn.execute(
                f"SELECT COUNT(*) AS c FROM devices d WHERE {dept_where} AND d.device_status != ''", dept_params
            ).fetchone()["c"],
            "software_total": conn.execute(
                f"SELECT COUNT(*) AS c FROM software s JOIN devices d ON d.serial=s.device_serial WHERE {dept_where}",
                dept_params,
            ).fetchone()["c"],
        }
        filters["page"] = str(page)
        self._html(
            200,
            html.department_page(
                dept_name,
                token,
                rows,
                total,
                stats,
                filters,
                distinct_options(conn, "site_name"),
                distinct_options(conn, "device_type"),
                software_counts(conn, [row["serial"] for row in rows]),
                batch_options=batch_options(conn, include_blank=True),
            ),
        )

    def _device_permission(self, device):
        if self._is_admin():
            return True
        if self.session.get("role") == "hr" and self.session.get("token"):
            return device["site_name"] == self.session.get("site")
        return (
            self.session.get("role") == "dept"
            and self.session.get("token")
            and db.department_label(device["department"]) == self.session.get("dept")
        )

    def _device_detail(self, conn, serial):
        device = db.get_device(conn, serial)
        if not device:
            return self._html(404, html.error_page(404, "设备不存在。", self.session))
        if not (self._is_admin() or self.session.get("role") in ("dept", "hr")):
            return self._redirect("/login?next=" + quote(f"/device/{serial}"))
        if not self._device_permission(device):
            return self._html(403, html.error_page(403, "这台设备不属于当前入口的范围。", self.session))

        back_url = safe_path(
            self.query.get("back", ""),
            "/devices" if self._is_admin() else self._home_for_session(),
        )
        employee = db.get_employee(conn, device["ul_id"])
        software_rows = conn.execute(
            "SELECT * FROM software WHERE device_serial = ? ORDER BY id", (serial,)
        ).fetchall()
        audit_rows = conn.execute(
            "SELECT * FROM audit_log WHERE device_serial = ? ORDER BY id DESC LIMIT 100", (serial,)
        ).fetchall()
        try:
            raw = json.loads(device["raw_json"] or "{}")
        except json.JSONDecodeError:
            raw = {}
        notice = NOTICES.get(self.query.get("notice", ""), "")
        error = ERRORS.get(self.query.get("error", ""), "")
        self._html(
            200,
            html.device_detail_page(
                device,
                list(raw.items()),
                employee,
                software_rows,
                audit_rows,
                can_edit=True,
                is_admin=self._is_admin(),
                dept_options=department_options(conn),
                back_url=back_url,
                csrf=self.session.get("csrf", ""),
                error=error,
                notice=notice,
            ),
        )

    def _device_update(self, conn, serial):
        device = db.get_device(conn, serial)
        if not device:
            return self._html(404, html.error_page(404, "设备不存在。", self.session))
        if not self._device_permission(device):
            return self._redirect(f"/device/{serial}?error=denied")
        back_url = safe_path(self.form.get("back", ""), f"/device/{serial}")
        values = {
            "asset_owner": (self.form.get("asset_owner", "") or "").strip(),
            "device_status": (self.form.get("device_status", "") or "").strip(),
            "eurofins_domain": (self.form.get("eurofins_domain", "") or "").strip(),
            "ul_new_serial": (self.form.get("ul_new_serial", "") or "").strip()[:120],
            "old_device_destination": (self.form.get("old_device_destination", "") or "").strip()[:200],
        }
        if self._is_admin() and "department" in self.form:
            dept = (self.form.get("department", "") or "").strip()
            dept = "" if dept == config.UNASSIGNED_DEPARTMENT else dept
            allowed_depts = {
                row["name"] for row in conn.execute("SELECT name FROM departments").fetchall()
            }
            if dept and dept not in allowed_depts:
                return self._redirect(f"/device/{serial}?error=invalid&back={quote(back_url)}")
            values["department"] = dept

        if (
            values["asset_owner"] not in config.ASSET_OWNERS
            or values["device_status"] not in config.DEVICE_STATUSES
            or values["eurofins_domain"] not in config.DOMAIN_VALUES
        ):
            return self._redirect(f"/device/{serial}?error=invalid&back={quote(back_url)}")

        changed = db.update_device(
            conn, device, self._actor(), values, allow_department=self._is_admin()
        )
        if self._is_admin() and "department" in values:
            db.refresh_departments(conn)
        notice = "saved" if changed else "unchanged"
        self._redirect(f"/device/{serial}?notice={notice}&back={quote(back_url)}")

    def _software_add(self, conn, serial):
        device = db.get_device(conn, serial)
        if not device:
            return self._html(404, html.error_page(404, "设备不存在。", self.session))
        if not self._device_permission(device):
            return self._redirect(f"/device/{serial}?error=denied")
        name = (self.form.get("name", "") or "").strip()[:160]
        version = (self.form.get("version", "") or "").strip()[:80]
        category = (self.form.get("category", "") or "").strip()
        if not name or category not in config.SOFTWARE_CATEGORIES:
            return self._redirect(f"/device/{serial}?error=invalid")
        db.add_software(conn, device, self._actor(), name, version, category)
        self._redirect(f"/device/{serial}?notice=software_added")

    def _software_delete(self, conn, serial, software_id):
        device = db.get_device(conn, serial)
        if not device:
            return self._html(404, html.error_page(404, "设备不存在。", self.session))
        if not self._device_permission(device):
            return self._redirect(f"/device/{serial}?error=denied")
        ok = db.delete_software(conn, device, self._actor(), software_id)
        notice = "software_deleted" if ok else "unchanged"
        self._redirect(f"/device/{serial}?notice={notice}")

    def _summary_filters(self):
        return {
            "site": self.query.get("site", "") or "",
            "status": self.query.get("status", "") or "all",
            "ul_status": self.query.get("ul_status", "") or "all",
            "q": self.query.get("q", "") or "",
        }

    def _summary(self, conn):
        rows, stats, distribution = confirmation_summary_data(conn)
        filters = self._summary_filters()
        filtered = filter_summary(rows, filters)
        site_options = [(stat["name"], stat["label"]) for stat in stats]
        self._html(
            200,
            html.summary_page(
                filtered, filters, stats, distribution, site_options, self.session
            ),
        )

    def _summary_export(self, conn):
        rows, _stats, _distribution = confirmation_summary_data(conn)
        filters = self._summary_filters()
        filtered = filter_summary(rows, filters)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "姓名",
                "UL ID",
                "部门",
                "站点",
                "UL批次",
                "UL电脑发放状态",
                "系统认定的Eurofins办公电脑",
                "确认状态",
                "确认结果",
                "确认的办公电脑",
                "确认人",
                "确认时间",
                "备注",
            ]
        )
        for row in filtered:
            writer.writerow(
                [
                    row["name"],
                    row["user_id"],
                    row["department"],
                    row["site_label"],
                    row["ul_batch"],
                    SUMMARY_UL_LABELS.get(row["ul_status"], "未发放"),
                    row["office_text"],
                    "已确认" if row["confirmed"] else "未确认",
                    row["result_label"]
                    + ("（站点前缀不一致）" if row["site_mismatch"] else ""),
                    row["confirmed_machines"],
                    row["confirmer"],
                    row["confirmed_at"],
                    row["note"],
                ]
            )
        data = ("\ufeff" + output.getvalue()).encode("utf-8")
        filename = f"confirmation_summary_{db.now_str()[:10].replace('-', '')}.csv"
        self._send(
            200,
            "text/csv; charset=utf-8",
            data,
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    def _lab_admin(self, conn):
        rows = []
        totals = {"total": 0, "confirmed": 0, "pending": 0}
        for site in conn.execute("SELECT * FROM lab_sites ORDER BY sort_order, name").fetchall():
            _site_rows, total, confirmed = lab_site_rows(conn, site["name"])
            rows.append(
                {
                    "name": site["name"],
                    "label": config.SITE_LABELS.get(site["name"], site["name"]),
                    "token": site["token"],
                    "total": total,
                    "confirmed": confirmed,
                    "pending": total - confirmed,
                }
            )
            totals["total"] += total
            totals["confirmed"] += confirmed
            totals["pending"] += total - confirmed
        host = self.headers.get("Host") or "localhost"
        proto = (self.headers.get("X-Forwarded-Proto") or "http").split(",")[0].strip()
        prefix = self._prefix()
        self._html(200, html.lab_admin_page(rows, totals, f"{proto}://{host}{prefix}"))

    def _lab_filters(self):
        return {
            "status": self.query.get("status", "") or "",
            "alloc": self.query.get("alloc", "") or "",
            "ul_status": self.query.get("ul_status", "") or "",
            "q": self.query.get("q", "") or "",
        }

    def _lab_operator(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if config.LAB_OPERATOR_COOKIE not in cookie:
            return ""
        return unquote(cookie[config.LAB_OPERATOR_COOKIE].value or "").strip()[:60]

    def _lab_set_operator(self, name):
        self.extra_cookies.append(
            f"{config.LAB_OPERATOR_COOKIE}={quote(name)}; Path={self._prefix()}/lab; HttpOnly; "
            f"SameSite=Lax; Max-Age={config.LAB_OPERATOR_MAX_AGE}"
        )

    def _lab_operator_page(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        label = config.SITE_LABELS.get(site["name"], site["name"])
        next_url = safe_path(self.query.get("next", ""), f"/lab/{token}")
        if not next_url.startswith(f"/lab/{token}"):
            next_url = f"/lab/{token}"
        error = "请填写操作人姓名。" if self.query.get("error") == "name" else ""
        self._html(
            200,
            html.lab_operator_page(
                label, token, self.session, self._lab_operator(), next_url, error
            ),
        )

    def _lab_operator_save(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        name = (self.form.get("name", "") or "").strip()[:60]
        next_url = safe_path(self.form.get("next", ""), f"/lab/{token}")
        if not next_url.startswith(f"/lab/{token}"):
            next_url = f"/lab/{token}"
        if not name:
            return self._redirect(
                f"/lab/{token}/operator?error=name&next=" + quote(next_url)
            )
        self._lab_set_operator(name)
        self._redirect(next_url)

    def _lab_site(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        site_name = site["name"]
        label = config.SITE_LABELS.get(site_name, site_name)
        rows, total, confirmed = lab_site_rows(conn, site_name)
        filters = self._lab_filters()
        operator = self._lab_operator()
        if not operator:
            next_params = {key: value for key, value in filters.items() if value}
            next_path = f"/lab/{token}" + (
                ("?" + urlencode(next_params)) if next_params else ""
            )
            return self._redirect(
                f"/lab/{token}/operator?error=name&next=" + quote(next_path)
            )
        rows = filter_lab_rows(rows, filters)
        notice = ""
        if self.query.get("revoked"):
            notice = "已撤销确认，该人员已回到未确认状态。"
        if self.query.get("saved"):
            notice = "确认已保存。"
            try:
                ignored = int(self.query.get("ignored", "0") or 0)
            except ValueError:
                ignored = 0
            if ignored > 0:
                notice = (
                    f"确认已保存；已忽略 {ignored} 条机器记录"
                    "（选择“确认没有独立办公电脑”或“该员工没有欧陆的独立办公电脑”时不允许保留机器记录）。"
                )
        errors = {
            "name": "请填写确认人姓名。",
            "result": "请选择与系统当前认定一致的确认结果。",
            "has_machines": "选择「有独立办公电脑」时，至少填写一台办公电脑的机器名或序列号。",
            "ledger_machines": "选择「台账有误，实际有办公电脑」时，必须至少填写一台办公电脑的机器名。",
            "machine_prefix": "办公电脑机器名需以 PTCN 开头，实验室非管理电脑（I/O 开头）不计入办公电脑。",
            "invalid": "链接或人员不匹配，请刷新后重试。",
        }
        error = errors.get(self.query.get("error", ""), "")
        self._html(
            200,
            html.lab_site_page(
                label,
                site_name,
                token,
                rows,
                total,
                confirmed,
                filters,
                self.session,
                operator,
                notice,
                error,
            ),
        )

    def _lab_machines_from_form(self):
        keys = self.form_lists.get("machine_key", [])
        hosts = self.form_lists.get("machine_host", [])
        serials = self.form_lists.get("machine_serial", [])
        primary_key = (self.form.get("machine_primary", "") or "").strip()
        count = max(len(keys), len(hosts), len(serials))
        machines = []
        for index in range(count):
            hostname = (hosts[index] if index < len(hosts) else "").strip()[:120]
            serial = (serials[index] if index < len(serials) else "").strip()[:120]
            if not hostname and not serial:
                continue
            key = (keys[index] if index < len(keys) else "").strip()
            machines.append(
                {
                    "hostname": hostname,
                    "serial": serial,
                    "primary": bool(primary_key and key == primary_key),
                }
            )
        if not machines:
            return []
        if not any(machine["primary"] for machine in machines):
            machines[0]["primary"] = True
        return machines

    def _lab_save(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        site_name = site["name"]
        user_id = (self.form.get("user_id", "") or "").strip()
        employee = db.get_employee(conn, user_id)
        if employee is None or location_to_site(employee["location"]) != site_name:
            return self._redirect(f"/lab/{token}?error=invalid")
        confirmer = self._lab_operator()
        if not confirmer:
            return self._redirect(
                f"/lab/{token}/operator?error=name&next=" + quote(f"/lab/{token}")
            )

        all_rows, _unassociated = allocation_rows(conn)
        allocation = next((row for row in all_rows if row["user_id"] == user_id), None)
        has_system = bool(allocation and allocation["office"])
        allowed = {"has_pc", "no_pc"} if has_system else {"ledger_error", "shared"}
        result = (self.form.get("result", "") or "").strip()
        if result not in allowed:
            return self._redirect(f"/lab/{token}?error=result#u-{quote(user_id)}")

        machines = self._lab_machines_from_form()
        ignored = 0
        if result == "ledger_error":
            if not any(machine["hostname"] for machine in machines):
                return self._redirect(
                    f"/lab/{token}?error=ledger_machines#u-{quote(user_id)}"
                )
        elif result == "has_pc":
            if not machines:
                return self._redirect(
                    f"/lab/{token}?error=has_machines#u-{quote(user_id)}"
                )
        else:
            ignored = len(machines)
            machines = []
        if machines and any(
            not (machine["hostname"] or "").strip().upper().startswith("PTCN")
            for machine in machines
        ):
            return self._redirect(
                f"/lab/{token}?error=machine_prefix#u-{quote(user_id)}"
            )
        site_prefix = next(
            (prefix for prefix, name in HOSTNAME_SITE_PREFIXES.items() if name == site_name),
            "",
        )
        site_mismatch = 1 if site_prefix and any(
            not (machine["hostname"] or "").strip().upper().startswith(site_prefix)
            for machine in machines
        ) else 0

        note = (self.form.get("note", "") or "").strip()[:500]
        old = conn.execute(
            "SELECT * FROM lab_confirmations WHERE site = ? AND user_id = ?",
            (site_name, user_id),
        ).fetchone()
        now = db.now_str()
        confirmed_at = old["confirmed_at"] if old is not None else now
        conn.execute(
            """
            INSERT INTO lab_confirmations(
                site, user_id, result, has_pc, site_mismatch, machines, note, confirmer, confirmed_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(site, user_id) DO UPDATE SET
                result=excluded.result, has_pc=excluded.has_pc,
                site_mismatch=excluded.site_mismatch, machines=excluded.machines,
                note=excluded.note, confirmer=excluded.confirmer, updated_at=excluded.updated_at
            """,
            (
                site_name,
                user_id,
                result,
                1 if result in ("has_pc", "ledger_error") else 0,
                site_mismatch,
                json.dumps(machines, ensure_ascii=False),
                note,
                confirmer,
                confirmed_at,
                now,
            ),
        )
        conn.execute(
            "UPDATE lab_sites SET last_confirmer = ? WHERE name = ?",
            (confirmer, site_name),
        )

        old_summary = "未确认"
        if old is not None:
            try:
                old_machines = json.loads(old["machines"] or "[]")
            except ValueError:
                old_machines = []
            old_summary = (
                LAB_RESULT_LABELS.get(old["result"], old["result"] or "未确认")
                + " · "
                + lab_machine_summary(old_machines)
            )
        new_summary = LAB_RESULT_LABELS.get(result, result) + " · " + lab_machine_summary(machines)
        db.record_lab_audit(conn, site_name, employee, confirmer, old_summary, new_summary, note)
        conn.commit()
        self._redirect(
            f"/lab/{token}?saved=1&ignored={ignored}#u-{quote(user_id)}"
        )

    def _lab_revoke(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        site_name = site["name"]
        user_id = (self.form.get("user_id", "") or "").strip()
        employee = db.get_employee(conn, user_id)
        if employee is None or location_to_site(employee["location"]) != site_name:
            return self._redirect(f"/lab/{token}?error=invalid")

        next_url = safe_path(self.form.get("next", ""), f"/lab/{token}")
        if not next_url.startswith(f"/lab/{token}"):
            next_url = f"/lab/{token}"
        separator = "&" if "?" in next_url else "?"

        confirmer = self._lab_operator()
        if not confirmer:
            return self._redirect(
                f"/lab/{token}/operator?error=name&next=" + quote(next_url)
            )

        old = conn.execute(
            "SELECT * FROM lab_confirmations WHERE site = ? AND user_id = ?",
            (site_name, user_id),
        ).fetchone()
        if old is None:
            return self._redirect(f"{next_url}{separator}revoked=1")

        try:
            machines = json.loads(old["machines"] or "[]")
        except ValueError:
            machines = []
        if not isinstance(machines, list):
            machines = []
        old_summary = (
            LAB_RESULT_LABELS.get(old["result"], old["result"] or "未确认")
            + " · "
            + lab_machine_summary(machines)
        )
        if old["note"]:
            old_summary += " · 备注：" + old["note"]
        old_summary += (
            f" · 原确认人：{old['confirmer']} · 原确认时间：{old['updated_at']}"
        )

        conn.execute(
            "DELETE FROM lab_confirmations WHERE site = ? AND user_id = ?",
            (site_name, user_id),
        )
        db.record_lab_audit(
            conn, site_name, employee, confirmer, old_summary, "未确认（已撤销）", "撤销确认"
        )
        conn.commit()
        self._redirect(f"{next_url}{separator}revoked=1")

    def _lab_export(self, conn, token):
        site = lab_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "实验室经理链接无效。", self.session))
        site_name = site["name"]
        rows, _total, _confirmed = lab_site_rows(conn, site_name)
        if self.query.get("include_test") != "1":
            rows = [
                item
                for item in rows
                if not (
                    item["employee"]["is_test"]
                    if "is_test" in item["employee"].keys()
                    else 0
                )
            ]
        rows = filter_lab_rows(rows, self._lab_filters())
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "站点",
                "姓名",
                "UL ID",
                "邮箱",
                "系统认定",
                "系统办公电脑(机器名|序列号|状态)",
                "UL电脑状态(已发放/未发放|机器名·序列号)",
                "确认结果",
                "确认的办公电脑(机器名|序列号|主力)",
                "备注",
                "确认人",
                "确认时间",
            ]
        )
        for item in rows:
            employee = item["employee"]
            is_test = bool(employee["is_test"]) if "is_test" in employee.keys() else False
            allocation = item["allocation"]
            confirmation = item["confirmation"]
            office = allocation["office"] if allocation else []
            system_machines = " | ".join(
                f"{machine['hostname']}|{machine['serial']}|{machine['status'] or '未填写'}"
                for machine in office
            )
            ul_devices = allocation["ul_devices"] if allocation else []
            ul_text = " | ".join(
                f"{device['name'] or '机器名未录入'}|{device['serial']}"
                for device in ul_devices
            )
            if ul_devices:
                ul_value = "已发放 · 机器号/序列号：" + ul_text
            elif allocation and allocation["ul_batch"]:
                ul_value = "已发放 · 待录机器信息"
            else:
                ul_value = "未发放"
            saved = (
                item["saved_machines"]
                if confirmation is not None
                and confirmation["result"] in ("has_pc", "ledger_error")
                else []
            )
            saved_text = " | ".join(
                f"{machine.get('hostname', '')}|{machine.get('serial', '')}|"
                f"{'是' if machine.get('primary') else '否'}"
                for machine in saved
            )
            writer.writerow(
                [
                    site_name,
                    employee["name"] + ("（测试）" if is_test else ""),
                    "" if is_test else employee["user_id"],
                    employee["email"],
                    allocation["status"] if allocation else "未分配",
                    system_machines,
                    ul_value,
                    LAB_RESULT_LABELS.get(confirmation["result"], confirmation["result"]) if confirmation else "未确认",
                    saved_text,
                    confirmation["note"] if confirmation else "",
                    confirmation["confirmer"] if confirmation else "",
                    confirmation["updated_at"] if confirmation else "",
                ]
            )
        data = ("\ufeff" + output.getvalue()).encode("utf-8")
        filename = f"lab_{token[:8]}_{db.now_str()[:10].replace('-', '')}.csv"
        self._send(
            200,
            "text/csv; charset=utf-8",
            data,
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ---------- lab PC & software collection ----------
    PC_NOTICES = {
        "saved": "记录已保存。",
        "deleted": "记录已删除。",
    }
    PC_ERRORS = {
        "required": "机器名和负责人为必填项。",
        "notfound": "记录不存在或无权修改，请刷新页面后重试。",
        "name": "请填写填写人姓名。",
        "invalid": "填写链接无效，请向管理员确认链接。",
    }

    def _pc_legacy_token(self, token):
        return auth.hmac.compare_digest(token, db.make_pc_token())

    def _pc_operator_name(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if config.PC_OPERATOR_COOKIE not in cookie:
            return ""
        return unquote(cookie[config.PC_OPERATOR_COOKIE].value or "").strip()[:60]

    def _pc_set_operator(self, name):
        self.extra_cookies.append(
            f"{config.PC_OPERATOR_COOKIE}={quote(name)}; Path={self._prefix()}/pc; "
            f"HttpOnly; SameSite=Lax; Max-Age={config.PC_OPERATOR_MAX_AGE}"
        )

    def _pc_url(self, path):
        return f"{self._prefix()}{path}"

    def _pc_operator_page(self, conn, token):
        if pc_site_by_token(token) is None:
            if self._pc_legacy_token(token):
                return self._redirect(self._pc_url(f"/pc/{token}"))
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        default_next = self._pc_url(f"/pc/{token}")
        next_url = safe_path(self.query.get("next", ""), default_next)
        if not next_url.startswith(default_next):
            next_url = default_next
        error = self.PC_ERRORS.get(self.query.get("error", ""), "")
        self._html(
            200,
            pc_html.pc_operator_page(
                token,
                self.session,
                self._pc_operator_name(),
                next_url,
                error,
                self._prefix(),
            ),
        )

    def _pc_operator_save(self, conn, token):
        if pc_site_by_token(token) is None:
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        name = (self.form.get("name", "") or "").strip()[:60]
        default_next = self._pc_url(f"/pc/{token}")
        next_url = safe_path(self.form.get("next", ""), default_next)
        if not next_url.startswith(default_next):
            next_url = default_next
        if not name:
            return self._redirect(
                self._pc_url(f"/pc/{token}/operator")
                + "?error=name&next="
                + quote(next_url)
            )
        self._pc_set_operator(name)
        self._redirect(next_url)

    def _pc_collect(self, conn, token):
        site = pc_site_by_token(token)
        if site is None:
            if self._pc_legacy_token(token):
                return self._html(
                    200,
                    pc_html.pc_site_select_page(
                        self.session, pc_sites(), self._prefix()
                    ),
                )
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        operator = self._pc_operator_name()
        if not operator or self.query.get("switch") == "1":
            return self._redirect(
                self._pc_url(f"/pc/{token}/operator")
                + "?next="
                + quote(self._pc_url(f"/pc/{token}"))
            )

        error = self.PC_ERRORS.get(self.query.get("error", ""), "")
        notice = ""
        notice_tone = "ok"
        if self.query.get("saved"):
            notice = self.PC_NOTICES["saved"]
            try:
                duplicates = int(self.query.get("dup", "0") or 0)
            except ValueError:
                duplicates = 0
            if duplicates > 0:
                notice = (
                    f"记录已保存。注意：另有 {duplicates} 条记录使用了相同的机器名，"
                    "请确认是否重复登记。"
                )
                notice_tone = "warn"
        elif self.query.get("deleted"):
            notice = self.PC_NOTICES["deleted"]

        q = (self.query.get("q", "") or "").strip()
        rows, _locations, total, _groups, _dups = pc_record_rows(
            conn, {"site": site["name"], "q": q}
        )
        self._html(
            200,
            pc_html.pc_site_page(
                token,
                site,
                self.session,
                operator,
                rows,
                q,
                total,
                notice,
                notice_tone,
                error,
                self._prefix(),
            ),
        )

    def _pc_form(self, conn, token, record_id=0):
        site = pc_site_by_token(token)
        if site is None:
            if self._pc_legacy_token(token):
                return self._redirect(self._pc_url(f"/pc/{token}"))
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        path = self._pc_url(
            f"/pc/{token}/edit/{record_id}" if record_id else f"/pc/{token}/new"
        )
        operator = self._pc_operator_name()
        if not operator:
            return self._redirect(
                self._pc_url(f"/pc/{token}/operator") + "?next=" + quote(path)
            )
        record = None
        software = [{}]
        if record_id:
            row = pc_get_record(conn, record_id)
            if row is None or (row["site"] or "") != site["name"]:
                return self._redirect(self._pc_url(f"/pc/{token}?error=notfound"))
            record = dict(row)
            software = [
                dict(item) for item in pc_get_software(conn, record_id)
            ] or [{}]
        error = self.PC_ERRORS.get(self.query.get("error", ""), "")
        suggestions = pc_software_suggestions(conn)
        self._html(
            200,
            pc_html.pc_form_page(
                token,
                site,
                self.session,
                operator,
                record,
                software,
                error,
                prefix=self._prefix(),
                suggestions=suggestions,
            ),
        )

    def _pc_software_from_form(self):
        names = self.form_lists.get("software_name", [])
        versions = self.form_lists.get("software_version", [])
        purposes = self.form_lists.get("software_purpose", [])
        vendors = self.form_lists.get("software_vendor", [])
        licenses = self.form_lists.get("software_license", [])
        count = max(len(names), len(versions), len(purposes), len(vendors), len(licenses))
        rows = []
        for index in range(count):
            name = (names[index] if index < len(names) else "").strip()[:160]
            if not name:
                continue
            license_type = (licenses[index] if index < len(licenses) else "").strip()
            if license_type not in config.PC_LICENSE_LABELS:
                license_type = ""
            rows.append(
                {
                    "name": name,
                    "version": (versions[index] if index < len(versions) else "").strip()[:80],
                    "purpose": (purposes[index] if index < len(purposes) else "").strip()[:160],
                    "vendor": (vendors[index] if index < len(vendors) else "").strip()[:120],
                    "license_type": license_type,
                }
            )
        return rows

    def _pc_save(self, conn, token):
        site = pc_site_by_token(token)
        if site is None:
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        record_id = 0
        try:
            record_id = int((self.form.get("record_id", "") or "0").strip() or 0)
        except ValueError:
            record_id = 0
        form_path = self._pc_url(
            f"/pc/{token}/edit/{record_id}" if record_id else f"/pc/{token}/new"
        )
        operator = self._pc_operator_name()
        if not operator:
            return self._redirect(
                self._pc_url(f"/pc/{token}/operator")
                + "?next="
                + quote(form_path)
            )

        old_record = None
        if record_id:
            old_record = pc_get_record(conn, record_id)
            if old_record is None or (old_record["site"] or "") != site["name"]:
                return self._redirect(self._pc_url(f"/pc/{token}?error=notfound"))

        machine_name = (self.form.get("machine_name", "") or "").strip()[:120]
        owner = (self.form.get("owner", "") or "").strip()[:120]
        serial = (self.form.get("serial", "") or "").strip()[:120]
        if "os_version_select" in self.form:
            os_selected = (self.form.get("os_version_select", "") or "").strip()
            if os_selected == "__other__":
                os_version = (self.form.get("os_version_other", "") or "").strip()[:120]
            elif os_selected in config.PC_OS_OPTIONS:
                os_version = os_selected
            else:
                os_version = ""
        else:
            os_version = (self.form.get("os_version", "") or "").strip()[:120]
        location = (self.form.get("location", "") or "").strip()[:160]
        comment = (
            (self.form.get("comment", "") or "").replace("\r\n", "\n").strip()[:2000]
        )
        network_status = (self.form.get("network_status", "") or "").strip()
        if network_status not in config.PC_NETWORK_LABELS:
            network_status = ""
        software = self._pc_software_from_form()

        def render_error(message):
            values = {
                "id": record_id,
                "machine_name": machine_name,
                "owner": owner,
                "serial": serial,
                "os_version": os_version,
                "location": location,
                "comment": comment,
                "network_status": network_status,
            }
            self._html(
                200,
                pc_html.pc_form_page(
                    token,
                    site,
                    self.session,
                    operator,
                    values,
                    software or [{}],
                    message,
                    prefix=self._prefix(),
                    suggestions=pc_software_suggestions(conn),
                ),
            )

        if not machine_name or not owner:
            return render_error(self.PC_ERRORS["required"])

        duplicates = pc_duplicate_count(
            conn, machine_name, exclude_id=record_id if record_id else 0
        )
        now = db.now_str()
        if record_id:
            conn.execute(
                "UPDATE lab_pc_records SET machine_name=?, serial=?, os_version=?, owner=?, "
                "location=?, site=?, comment=?, network_status=?, operator=?, updated_at=? "
                "WHERE id=?",
                (
                    machine_name,
                    serial,
                    os_version,
                    owner,
                    location,
                    site["name"],
                    comment,
                    network_status,
                    operator,
                    now,
                    record_id,
                ),
            )
            conn.execute(
                "DELETE FROM lab_pc_software WHERE record_id = ?", (record_id,)
            )
        else:
            cursor = conn.execute(
                "INSERT INTO lab_pc_records("
                "machine_name, serial, os_version, owner, location, site, comment, "
                "network_status, operator, created_at, updated_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    machine_name,
                    serial,
                    os_version,
                    owner,
                    location,
                    site["name"],
                    comment,
                    network_status,
                    operator,
                    now,
                    now,
                ),
            )
            record_id = cursor.lastrowid

        for index, item in enumerate(software):
            conn.execute(
                "INSERT INTO lab_pc_software("
                "record_id, name, version, purpose, vendor, license_type, sort_order"
                ") VALUES(?,?,?,?,?,?,?)",
                (
                    record_id,
                    item["name"],
                    item["version"],
                    item["purpose"],
                    item["vendor"],
                    item["license_type"],
                    index,
                ),
            )
        conn.commit()
        self._redirect(self._pc_url(f"/pc/{token}?saved=1&dup={duplicates}"))

    def _pc_delete(self, conn, token):
        site = pc_site_by_token(token)
        if site is None:
            return self._html(404, html.error_page(404, "填写链接无效。", self.session))
        operator = self._pc_operator_name()
        if not operator:
            return self._redirect(
                self._pc_url(f"/pc/{token}/operator")
                + "?next="
                + quote(self._pc_url(f"/pc/{token}"))
            )
        try:
            record_id = int((self.form.get("record_id", "") or "0").strip() or 0)
        except ValueError:
            record_id = 0
        row = pc_get_record(conn, record_id) if record_id else None
        if row is None or (row["site"] or "") != site["name"]:
            return self._redirect(self._pc_url(f"/pc/{token}?error=notfound"))
        conn.execute("DELETE FROM lab_pc_software WHERE record_id = ?", (record_id,))
        conn.execute("DELETE FROM lab_pc_records WHERE id = ?", (record_id,))
        conn.commit()
        self._redirect(self._pc_url(f"/pc/{token}?deleted=1"))

    def _pc_filters(self):
        return {
            "q": self.query.get("q", "") or "",
            "location": self.query.get("location", "") or "",
            "license_type": self.query.get("license_type", "") or "",
            "network_status": self.query.get("network_status", "") or "",
        }

    def _pc_stats(self, conn):
        software_filter = (self.query.get("software", "") or "").strip()
        stats = pc_stats_data(conn, software_filter)
        self._html(
            200,
            pc_html.pc_stats_page(
                stats,
                software_filter,
                stats["detail"],
                self.session,
                self._prefix(),
            ),
        )

    def _pc_admin(self, conn):
        filters = self._pc_filters()
        rows, locations, total, duplicate_groups, duplicate_records = pc_record_rows(
            conn, filters
        )
        host = self.headers.get("Host") or "localhost"
        proto = (self.headers.get("X-Forwarded-Proto") or "http").split(",")[0].strip()
        base = f"{proto}://{host}{self._prefix()}"
        site_links = [
            {"label": site["label"], "url": base + "/pc/" + site["token"]}
            for site in pc_sites()
        ]
        self._html(
            200,
            pc_html.pc_admin_page(
                rows,
                filters,
                locations,
                total,
                duplicate_groups,
                duplicate_records,
                site_links,
                self.session,
                self._prefix(),
            ),
        )

    def _pc_admin_export(self, conn):
        mode = "software" if self.query.get("mode") == "software" else "computer"
        rows, _locations, _total, _groups, _records = pc_record_rows(
            conn, self._pc_filters()
        )
        output = io.StringIO()
        writer = csv.writer(output)
        if mode == "software":
            writer.writerow(
                [
                    "站点",
                    "机器名",
                    "序列号",
                    "操作系统版本",
                    "联网状态",
                    "负责人",
                    "电脑位置",
                    "软件名称",
                    "版本",
                    "用途",
                    "供应商",
                    "授权类型",
                    "备注",
                    "重复机器名",
                    "填写人",
                    "更新时间",
                ]
            )
            for row in rows:
                duplicate = (
                    f"是（共{row['duplicate_count']}条）"
                    if row["duplicate_count"] > 1
                    else ""
                )
                site_label = config.PC_SITE_LABELS.get(
                    row.get("site") or "", "未分配站点"
                )
                software = row["software"] or [{}]
                for item in software:
                    writer.writerow(
                        [
                            site_label,
                            row["machine_name"],
                            row["serial"],
                            row["os_version"],
                            row.get("network_status") or "未填",
                            row["owner"],
                            row["location"],
                            item.get("name") or "",
                            item.get("version") or "",
                            item.get("purpose") or "",
                            item.get("vendor") or "",
                            config.PC_LICENSE_LABELS.get(
                                item.get("license_type") or "",
                                item.get("license_type") or "",
                            ) or "未填",
                            row.get("comment") or "",
                            duplicate,
                            row["operator"],
                            row["updated_at"],
                        ]
                    )
        else:
            writer.writerow(
                [
                    "站点",
                    "机器名",
                    "序列号",
                    "操作系统版本",
                    "联网状态",
                    "负责人",
                    "电脑位置",
                    "软件数量",
                    "软件明细",
                    "备注",
                    "重复机器名",
                    "填写人",
                    "更新时间",
                ]
            )
            for row in rows:
                duplicate = (
                    f"是（共{row['duplicate_count']}条）"
                    if row["duplicate_count"] > 1
                    else ""
                )
                site_label = config.PC_SITE_LABELS.get(
                    row.get("site") or "", "未分配站点"
                )
                writer.writerow(
                    [
                        site_label,
                        row["machine_name"],
                        row["serial"],
                        row["os_version"],
                        row.get("network_status") or "未填",
                        row["owner"],
                        row["location"],
                        row["software_count"],
                        pc_software_summary(row["software"]),
                        row.get("comment") or "",
                        duplicate,
                        row["operator"],
                        row["updated_at"],
                    ]
                )
        data = ("\ufeff" + output.getvalue()).encode("utf-8")
        filename = (
            "pc_software_"
            + db.now_str()[:10].replace("-", "")
            + ("_by_software" if mode == "software" else "_by_computer")
            + ".csv"
        )
        self._send(
            200,
            "text/csv; charset=utf-8",
            data,
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    def _hr_admin(self, conn):
        rows = []
        totals = {"people": 0, "confirmed": 0, "pending": 0, "question": 0, "devices": 0}
        for site in conn.execute("SELECT * FROM hr_sites ORDER BY sort_order, name").fetchall():
            data = hr_site_data(conn, site["name"])
            stats = data["stats"]
            rows.append(
                {
                    "name": site["name"],
                    "label": config.SITE_LABELS.get(site["name"], site["name"]),
                    "token": site["token"],
                    "stats": stats,
                }
            )
            for key in totals:
                totals[key] += stats[key]
        totals["unconfirmed"] = totals["people"] - totals["confirmed"]
        host = self.headers.get("Host") or "localhost"
        proto = self.headers.get("X-Forwarded-Proto") or "http"
        self._html(200, html.hr_admin_page(rows, totals, f"{proto}://{host}"))

    def _hr_home(self, conn, token):
        site = hr_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "HR 站点链接无效。", self.session))
        authorized = self._is_admin() or (
            self.session.get("role") == "hr" and self.session.get("token") == token
        )
        site_name = site["name"]
        label = config.SITE_LABELS.get(site_name, site_name)
        if not authorized:
            return self._html(200, html.hr_login_page(label, token, "", self.session))

        data = hr_site_data(conn, site_name)
        q = (self.query.get("q", "") or "").strip().lower()
        status = self.query.get("status", "") or ""
        employees = data["employees"]
        devices = list(data["devices"])
        if q:
            employees = [
                e
                for e in employees
                if q
                in " ".join([e["user_id"], e["name"], e["email"], e["manager"]]).lower()
            ]
            devices = [
                d
                for d in devices
                if q
                in " ".join(
                    [d["serial"], d["device_name"], d["model"], d["ul_id"], d["employee_name"]]
                ).lower()
            ]
        if status:
            employees = [e for e in employees if e["confirmation_status"] == status]
        self._html(
            200,
            html.hr_site_page(
                label,
                site_name,
                token,
                data,
                employees,
                devices,
                {"q": q, "status": status},
                NOTICES.get(self.query.get("notice", ""), ""),
                ERRORS.get(self.query.get("error", ""), ""),
            ),
        )

    def _post_hr_login(self, conn, token):
        site = hr_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "HR 站点链接无效。", self.session))
        label = config.SITE_LABELS.get(site["name"], site["name"])
        password = self.form.get("password", "")
        actor = (self.form.get("actor", "") or "").strip()[:60]
        if not actor or not auth.check_password(password):
            return self._html(
                401,
                html.hr_login_page(
                    label, token, "口令或操作人姓名不正确。" if actor else "请填写操作人姓名。", self.session
                ),
            )
        self._set_session(
            {
                "role": "hr",
                "site": site["name"],
                "token": token,
                "actor": actor,
                "csrf": self.session.get("csrf", auth.new_session()["csrf"]),
                "exp": 0,
            }
        )
        return self._redirect(f"/hr/{token}")

    def _hr_employee(self, conn, token, user_id):
        site = hr_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "HR 站点链接无效。", self.session))
        authorized = self._is_admin() or (
            self.session.get("role") == "hr" and self.session.get("token") == token
        )
        label = config.SITE_LABELS.get(site["name"], site["name"])
        if not authorized:
            return self._html(200, html.hr_login_page(label, token, "", self.session))
        employee = db.get_employee(conn, user_id)
        if not employee or location_to_site(employee["location"]) != site["name"]:
            return self._html(404, html.error_page(404, "人员不存在或不属于本站点。", self.session))
        devices = conn.execute(
            "SELECT * FROM devices WHERE ul_id = ? AND site_name = ? AND ad_excluded = 0 ORDER BY serial",
            (user_id, site["name"]),
        ).fetchall()
        audit_rows = conn.execute(
            "SELECT * FROM audit_log WHERE entity_type = 'employee' AND entity_id = ? "
            "ORDER BY id DESC LIMIT 100",
            (user_id,),
        ).fetchall()
        self._html(
            200,
            html.hr_employee_page(
                label,
                site["name"],
                token,
                employee,
                devices,
                audit_rows,
                self.session.get("csrf", ""),
                NOTICES.get(self.query.get("notice", ""), ""),
                ERRORS.get(self.query.get("error", ""), ""),
            ),
        )

    def _hr_employee_update(self, conn, token, user_id):
        site = hr_site_by_token(conn, token)
        if not site:
            return self._html(404, html.error_page(404, "HR 站点链接无效。", self.session))
        authorized = self._is_admin() or (
            self.session.get("role") == "hr" and self.session.get("token") == token
        )
        if not authorized:
            return self._redirect(f"/hr/{token}")
        employee = db.get_employee(conn, user_id)
        if not employee or location_to_site(employee["location"]) != site["name"]:
            return self._html(404, html.error_page(404, "人员不存在或不属于本站点。", self.session))
        values = {
            "name": (self.form.get("name", "") or "").strip()[:80],
            "email": (self.form.get("email", "") or "").strip()[:160],
            "employee_type": (self.form.get("employee_type", "") or "").strip()[:80],
            "manager": (self.form.get("manager", "") or "").strip()[:80],
            "confirmation_status": (self.form.get("confirmation_status", "") or "").strip(),
            "confirmation_note": (self.form.get("confirmation_note", "") or "").strip()[:1000],
        }
        if (
            not values["name"]
            or values["confirmation_status"] not in config.HR_STATUSES
        ):
            return self._redirect(f"/hr/{token}/employee/{user_id}?error=invalid")
        changed = db.update_employee(conn, employee, self._actor(), values)
        notice = "saved" if changed else "unchanged"
        self._redirect(f"/hr/{token}/employee/{user_id}?notice={notice}")

    def _departments(self, conn):
        rows = conn.execute(
            """
            SELECT dep.name, dep.token,
              (SELECT COUNT(*) FROM devices d WHERE
                 (dep.name = ? AND (d.department IS NULL OR d.department = ''))
                 OR (dep.name != ? AND d.department = dep.name)) AND d.ad_excluded = 0) AS device_count,
              (SELECT COUNT(*) FROM devices d WHERE
                 ((dep.name = ? AND (d.department IS NULL OR d.department = ''))
                  OR (dep.name != ? AND d.department = dep.name))
                 AND d.asset_owner != '' AND d.ad_excluded = 0) AS owner_filled,
              (SELECT COUNT(*) FROM devices d WHERE
                 ((dep.name = ? AND (d.department IS NULL OR d.department = ''))
                  OR (dep.name != ? AND d.department = dep.name))
                 AND d.device_status != '' AND d.ad_excluded = 0) AS status_filled
            FROM departments dep
            ORDER BY dep.sort_order, dep.name
            """,
            (config.UNASSIGNED_DEPARTMENT,) * 6,
        ).fetchall()
        host = self.headers.get("Host") or "localhost"
        proto = self.headers.get("X-Forwarded-Proto") or "http"
        base_url = f"{proto}://{host}"
        self._html(200, html.departments_page(rows, base_url))

    def _employees(self, conn):
        q = (self.query.get("q", "") or "").strip()
        location = self.query.get("location", "")
        match = self.query.get("match", "")
        batch = self.query.get("ul_batch", "")
        clauses = ["e.is_test = 0"]
        params = []
        if q:
            like = f"%{q}%"
            clauses.append("(e.name LIKE ? OR e.email LIKE ? OR e.user_id LIKE ? OR e.manager LIKE ?)")
            params.extend([like] * 4)
        if location:
            clauses.append("e.location = ?")
            params.append(location)
        if batch == "__blank__":
            clauses.append("(e.ul_batch IS NULL OR e.ul_batch = '')")
        elif batch:
            clauses.append("e.ul_batch = ?")
            params.append(batch)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        having = ""
        if match == "with":
            having = " WHERE device_count > 0"
        elif match == "without":
            having = " WHERE device_count = 0"
        rows = conn.execute(
            f"""
            SELECT * FROM (
              SELECT e.*, (SELECT COUNT(*) FROM devices d WHERE d.ul_id = e.user_id AND d.ad_excluded = 0) AS device_count
              FROM employees e{where}
            ){having}
            ORDER BY name
            """,
            params,
        ).fetchall()
        locations = [
            row["location"]
            for row in conn.execute(
                "SELECT DISTINCT location FROM employees WHERE location != '' ORDER BY location"
            ).fetchall()
        ]
        self._html(200, html.employees_page(rows, len(rows), self.query, locations, batch_options(conn, include_blank=True)))

    def _audit(self, conn):
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 500").fetchall()
        self._html(200, html.audit_page(rows))

    def _wave0(self, conn):
        wave = wave0_data(conn)
        self._html(200, html.wave0_page(wave, batch_options(conn)))

    def _allocation_filters(self):
        return {
            "status": self.query.get("status", "") or "all",
            "ul_status": self.query.get("ul_status", "") or "all",
            "confirm": self.query.get("confirm", "") or "all",
            "q": self.query.get("q", ""),
            "site": self.query.get("site", ""),
            "department": self.query.get("department", ""),
            "ul_batch": self.query.get("ul_batch", ""),
            "include_inactive": self.query.get("include_inactive", ""),
        }

    def _allocation(self, conn):
        filters = self._allocation_filters()
        all_rows, unassociated = allocation_rows(
            conn, filters.get("include_inactive") == "1"
        )
        all_rows = [row for row in all_rows if not row["is_test"]]
        filtered = filter_allocation(all_rows, filters)
        counts = {
            "total": len(all_rows),
            "assigned": sum(1 for r in all_rows if r["status"] == "已分配办公电脑"),
            "unassigned": sum(1 for r in all_rows if r["status"] == "未分配"),
            "nonoffice": sum(1 for r in all_rows if r["status"] == "仅持有非办公机"),
        }
        sites = sorted({r["site"] for r in all_rows if r["site"]})
        departments = sorted({d for r in all_rows for d in r["departments"]})
        batches = sorted({r["ul_batch"] for r in all_rows if r["ul_batch"]})

        machine_options = []
        seen_keys = set()
        for row in all_rows:
            for machine in row["office"]:
                key = allocation_machine_key(machine["serial"], machine["hostname"])
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                label = f"{machine['hostname']} · {machine['serial'] or '无序列号'} · {row['name']}"
                machine_options.append((key, label))
        for machine in unassociated:
            key = allocation_machine_key(machine["serial"], machine["hostname"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            label = f"{machine['hostname']} · {machine['serial'] or '无序列号'} · 未关联"
            machine_options.append((key, label))
        machine_options.sort(key=lambda item: item[1].lower())
        employee_options = [
            (row["user_id"], f"{row['name']} · UL {row['user_id']} · {row['site'] or '—'}")
            for row in all_rows
        ]

        self._html(
            200,
            html.allocation_page(
                filtered,
                unassociated,
                filters,
                counts,
                sites,
                departments,
                batches,
                self.session,
                machine_options,
                employee_options,
            ),
        )

    def _allocation_target(self):
        key = (self.form.get("machine_key", "") or "").strip()
        serial = (self.form.get("serial", "") or "").strip()
        hostname = (self.form.get("hostname", "") or "").strip()
        if key and not serial and not hostname:
            if key.startswith("HOST:"):
                hostname = key[5:]
            else:
                serial = key
        if serial or hostname:
            key = allocation_machine_key(serial, hostname)
        elif not key:
            key = allocation_machine_key(serial, hostname)
        return key, serial, hostname

    def _allocation_assign(self, conn):
        key, serial, hostname = self._allocation_target()
        user_id = (self.form.get("user_id", "") or "").strip()
        employee = db.get_employee(conn, user_id)
        if not key or employee is None:
            return self._redirect("/allocation")
        note = (self.form.get("note", "") or "").strip()[:200]
        old = conn.execute(
            "SELECT * FROM allocation_overrides WHERE machine_key = ?", (key,)
        ).fetchone()
        old_name = "未关联"
        if old is not None:
            serial = serial or old["serial"]
            hostname = hostname or old["hostname"]
            if old["employee_user_id"]:
                old_employee = db.get_employee(conn, old["employee_user_id"])
                old_name = old_employee["name"] if old_employee else old["employee_user_id"]
        conn.execute(
            """
            INSERT INTO allocation_overrides(machine_key, serial, hostname, employee_user_id, note, updated_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(machine_key) DO UPDATE SET
                serial=excluded.serial, hostname=excluded.hostname,
                employee_user_id=excluded.employee_user_id, note=excluded.note,
                updated_at=excluded.updated_at
            """,
            (key, serial, hostname, user_id, note, db.now_str()),
        )
        db.record_allocation_audit(
            conn, serial, hostname, self._actor(), old_name, employee["name"], note
        )
        conn.commit()
        self._redirect(safe_path(self.form.get("next", ""), "/allocation"))

    def _allocation_unassign(self, conn):
        key, serial, hostname = self._allocation_target()
        if not key:
            return self._redirect("/allocation")
        old = conn.execute(
            "SELECT * FROM allocation_overrides WHERE machine_key = ?", (key,)
        ).fetchone()
        old_name = "未关联"
        if old is not None:
            serial = serial or old["serial"]
            hostname = hostname or old["hostname"]
            if old["employee_user_id"]:
                old_employee = db.get_employee(conn, old["employee_user_id"])
                old_name = old_employee["name"] if old_employee else old["employee_user_id"]
        note = (self.form.get("note", "") or "").strip()[:200]
        conn.execute(
            """
            INSERT INTO allocation_overrides(machine_key, serial, hostname, employee_user_id, note, updated_at)
            VALUES(?,?,?,'',?,?)
            ON CONFLICT(machine_key) DO UPDATE SET
                serial=excluded.serial, hostname=excluded.hostname,
                employee_user_id='', note=excluded.note, updated_at=excluded.updated_at
            """,
            (key, serial, hostname, note, db.now_str()),
        )
        db.record_allocation_audit(
            conn, serial, hostname, self._actor(), old_name, "未关联", note
        )
        conn.commit()
        self._redirect(safe_path(self.form.get("next", ""), "/allocation"))

    def _allocation_reset(self, conn):
        key, serial, hostname = self._allocation_target()
        if not key:
            return self._redirect("/allocation")
        old = conn.execute(
            "SELECT * FROM allocation_overrides WHERE machine_key = ?", (key,)
        ).fetchone()
        if old is not None:
            serial = serial or old["serial"]
            hostname = hostname or old["hostname"]
            old_name = "未关联"
            if old["employee_user_id"]:
                old_employee = db.get_employee(conn, old["employee_user_id"])
                old_name = old_employee["name"] if old_employee else old["employee_user_id"]
            conn.execute(
                "DELETE FROM allocation_overrides WHERE machine_key = ?", (key,)
            )
            db.record_allocation_audit(
                conn, serial, hostname, self._actor(), old_name, "自动匹配（恢复）", ""
            )
            conn.commit()
        self._redirect(safe_path(self.form.get("next", ""), "/allocation"))

    def _allocation_export(self, conn):
        filters = self._allocation_filters()
        all_rows, _unassociated = allocation_rows(
            conn, filters.get("include_inactive") == "1"
        )
        all_rows = [row for row in all_rows if not row["is_test"]]
        filtered = filter_allocation(all_rows, filters)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "姓名",
                "UL ID",
                "邮箱",
                "部门",
                "站点",
                "UL批次",
                "PTCN办公电脑数",
                "办公电脑明细(机器名|序列号|设备状态|来源)",
                "UL电脑状态",
                "UL电脑明细(机器名|序列号)",
                "分配状态",
                "非办公机标注(机器名|序列号)",
            ]
        )
        for row in filtered:
            office_detail = " | ".join(
                f"{d['hostname']}|{d['serial']}|{d['status'] or '未填写'}|{d['source']}"
                for d in row["office"]
            )
            non_office_detail = " | ".join(
                f"{d['device_name']}|{d['serial']}" for d in row["non_office"]
            )
            writer.writerow(
                [
                    row["name"],
                    row["user_id"],
                    row["email"],
                    row["department"],
                    row["site"],
                    row["ul_batch"],
                    len(row["office"]),
                    office_detail,
                    {
                        "with_machine": "已发放 · 机器号/序列号",
                        "batch_only": "已发放 · 待录机器信息",
                    }.get(row["ul_status"], "未发放"),
                    " | ".join(
                        f"{device['name'] or '机器名未录入'}|{device['serial']}"
                        for device in row["ul_devices"]
                    ),
                    row["status"],
                    non_office_detail,
                ]
            )
        data = ("\ufeff" + output.getvalue()).encode("utf-8")
        filename = f"allocation_{db.now_str()[:10].replace('-', '')}.csv"
        self._send(
            200,
            "text/csv; charset=utf-8",
            data,
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    def _wave2_filters(self):
        return {
            "status": self.query.get("status", "not_received") or "not_received",
            "q": self.query.get("q", ""),
            "site": self.query.get("site", ""),
            "department": self.query.get("department", ""),
            "page": self.query.get("page", "1"),
        }

    def _wave2(self, conn):
        all_rows = wave2_people(conn)
        filters = self._wave2_filters()
        filtered = filter_wave2(all_rows, filters)
        pages = max(1, (len(filtered) + config.PAGE_SIZE - 1) // config.PAGE_SIZE)
        try:
            page = max(1, min(pages, int(filters["page"])))
        except ValueError:
            page = 1
        start = (page - 1) * config.PAGE_SIZE
        rows = filtered[start : start + config.PAGE_SIZE]
        counts = {
            "total": len(all_rows),
            "not_received": sum(1 for r in all_rows if r["status"] == "尚未拿到"),
            "pending": sum(1 for r in all_rows if r["status"] == "待确认"),
            "received": sum(1 for r in all_rows if r["status"] == "已拿 UL"),
        }
        sites = sorted({r["site"] for r in all_rows if r["site"]})
        departments = sorted({d for r in all_rows for d in r["departments"]})
        filters["page"] = str(page)
        self._html(
            200,
            html.wave2_page(rows, len(filtered), page, pages, filters, sites, departments, counts),
        )

    def _wave2_export(self, conn):
        all_rows = wave2_people(conn)
        filters = self._wave2_filters()
        filtered = filter_wave2(all_rows, filters)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "UL ID",
                "姓名",
                "邮箱",
                "主管",
                "员工类型",
                "站点",
                "部门",
                "判定",
                "名册Wave0",
                "UL新机序列号",
                "名下Eurofins设备数",
                "Eurofins设备明细(序列号|型号|部门|状态|新机序列号)",
            ]
        )
        for row in filtered:
            detail = " | ".join(
                f"{d['serial']}|{d['model']}|{d['department']}|{d['device_status']}|{d['ul_new_serial']}"
                for d in row["eurofins"]
            )
            writer.writerow(
                [
                    row["user_id"],
                    row["name"],
                    row["email"],
                    row["manager"],
                    row["employee_type"],
                    row["site"],
                    row["department"],
                    row["status"],
                    "是" if row["sig_batch"] else "否",
                    "是" if row["sig_new"] else "否",
                    len(row["eurofins"]),
                    detail,
                ]
            )
        data = ("\ufeff" + output.getvalue()).encode("utf-8")
        filename = f"wave2_pending_{db.now_str()[:10].replace('-', '')}.csv"
        self._send(
            200,
            "text/csv; charset=utf-8",
            data,
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )


def auth_new_expiry():
    import time

    return int(time.time()) + config.SESSION_HOURS * 3600


def main():
    db.init()
    server = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    server.daemon_threads = True
    print(f"EE PC Inventory listening on http://{config.HOST}:{config.PORT}", flush=True)
    print(f"Database: {config.DB_PATH}", flush=True)
    print(f"Seed: {config.SEED_PATH}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
