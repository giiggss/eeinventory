"""Regression check: PC collection pages must carry the deployment prefix.

Run with:  python scripts/check_pc_prefix.py
"""

from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import pc_html  # noqa: E402

PREFIX = "/eeinvenotry"
TOKEN = "0123456789abcdef"
SESSION = {"csrf": "csrf-token", "role": "admin", "actor": "tester"}
SITE = {"name": "上海 ( 陈行公路2168)", "label": "上海陈行", "token": TOKEN}
GLOBAL_PATHS = {"/", "/summary", "/lab", "/pc-admin", "/pc-stats", "/logout", "/login"}

ROW = {
    "id": 1,
    "site": SITE["name"],
    "machine_name": "PTCN002PCC00099",
    "serial": "SN-001",
    "os_version": "Windows 11",
    "owner": "张三",
    "location": "陈行实验室 3F",
    "operator": "张三",
    "updated_at": "2026-12-11 10:00:00",
    "comment": "用于示波器数据采集\n保留旧系统环境",
    "network_status": "LAN",
    "software_count": 1,
    "duplicate_count": 1,
    "software": [
        {
            "name": "Excel",
            "version": "2021",
            "purpose": "数据处理",
            "vendor": "Microsoft",
            "license_type": "perpetual",
        }
    ],
}
SITE_LINKS = [
    {
        "label": SITE["label"],
        "url": "https://files.example.com" + PREFIX + "/pc/" + TOKEN,
    }
]
STATS = {
    "total_pcs": 2,
    "software_total": 2,
    "site_count": 1,
    "comment_pcs": 1,
    "duplicate_groups": 0,
    "duplicate_records": 0,
    "sites": [
        {"label": SITE["label"], "pcs": 2, "software": 2, "avg": "1.0", "pct": 100}
    ],
    "licenses": [
        {"label": "永久", "count": 1, "pct": 50},
        {"label": "免费", "count": 1, "pct": 50},
        {"label": "订阅", "count": 0, "pct": 0},
        {"label": "未填", "count": 0, "pct": 0},
    ],
    "os": [{"label": "Windows 11", "count": 2, "pct": 100}],
    "network": [
        {"label": "LAN", "count": 1, "pct": 50},
        {"label": "Internet", "count": 1, "pct": 50},
        {"label": "Offline", "count": 0, "pct": 0},
        {"label": "未填", "count": 0, "pct": 0},
    ],
    "top_software": [{"name": "Excel", "entries": 1, "records": 1, "pct": 50}],
    "owners": [{"name": "张三", "count": 2, "pct": 100}],
    "detail": [],
}
MANY_SOFTWARE = [
    {
        "name": "Agilent 示波器 connector",
        "version": "5.2",
        "purpose": "示波器数据采集",
        "vendor": "Agilent",
        "license_type": "perpetual",
    },
    {
        "name": "LabView",
        "version": "2023",
        "purpose": "仪器控制",
        "vendor": "NI",
        "license_type": "subscription",
    },
    {
        "name": "Origin",
        "version": "2024",
        "purpose": "数据分析",
        "vendor": "OriginLab",
        "license_type": "perpetual",
    },
    {
        "name": "PuTTY",
        "version": "0.80",
        "purpose": "串口调试",
        "vendor": "",
        "license_type": "freeware",
    },
]
BLANK_LICENSE_ROW = dict(
    ROW,
    id=4,
    machine_name="IOT000004",
    software=[
        {
            "name": "PuTTY",
            "version": "0.80",
            "purpose": "串口调试",
            "vendor": "",
            "license_type": "",
        }
    ],
    software_count=1,
)

pages = {
    "operator": pc_html.pc_operator_page(
        TOKEN,
        SESSION,
        operator="张三",
        next_url=PREFIX + "/pc/" + TOKEN,
        prefix=PREFIX,
    ),
    "site": pc_html.pc_site_page(
        TOKEN,
        SITE,
        SESSION,
        "张三",
        [
            ROW,
            dict(ROW, id=2, machine_name="IOT000002", software=[], software_count=0),
            dict(
                ROW,
                id=3,
                machine_name="IOT000003",
                software=MANY_SOFTWARE,
                software_count=len(MANY_SOFTWARE),
            ),
            BLANK_LICENSE_ROW,
        ],
        "",
        4,
        prefix=PREFIX,
    ),
    "form": pc_html.pc_form_page(
        TOKEN,
        SITE,
        SESSION,
        "张三",
        ROW,
        [{}],
        prefix=PREFIX,
    ),
    "select": pc_html.pc_site_select_page(SESSION, [SITE], PREFIX),
    "admin": pc_html.pc_admin_page(
        [ROW, BLANK_LICENSE_ROW],
        {},
        ["陈行实验室 3F"],
        2,
        0,
        0,
        SITE_LINKS,
        SESSION,
        PREFIX,
    ),
    "stats": pc_html.pc_stats_page(STATS, "", [], SESSION, PREFIX),
}

ATTRIBUTE = re.compile(r'(?:href|action|src|data-edit-url)=["\'](/[^"\']*)["\']')
errors = []
for name, text in pages.items():
    if PREFIX + PREFIX in text:
        errors.append(f"{name}: duplicated prefix")
    for match in ATTRIBUTE.finditer(text):
        url = match.group(1)
        if url in GLOBAL_PATHS:
            continue
        if not url.startswith("/pc"):
            continue
        if not url.startswith(PREFIX + "/pc"):
            errors.append(f"{name}: missing prefix -> {url}")

form = pages["form"]
site_page = pages["site"]
for text in (
    "Excel 2021 · 永久",
    "用途：数据处理",
    "供应商：Microsoft",
    "Agilent 示波器 connector 5.2 · 永久；LabView 2023 · 订阅；Origin 2024 · 永久；等 4 个",
    "PuTTY 0.80 · 未填",
):
    if text not in site_page:
        errors.append(f"site: missing software detail {text}")
if "未登记软件" in site_page:
    errors.append("site: legacy empty-software text should be replaced by dash")
if "未填" not in pages["admin"]:
    errors.append("admin: blank license should display 未填")
if "pc-comment-badge" not in site_page or "用于示波器数据采集" not in site_page:
    errors.append("site: comment badge missing")
if "用于示波器数据采集" not in pages["admin"]:
    errors.append("admin: comment missing")
if "用于示波器数据采集" not in form:
    errors.append("form: comment textarea missing value")
if "/eeinvenotry/pc-stats" not in pages["admin"]:
    errors.append("admin: stats link missing")
if "/eeinvenotry/pc-admin" not in pages["stats"]:
    errors.append("stats: back link missing")
if "联网状态" not in site_page or ">LAN<" not in site_page:
    errors.append("site: network status missing")
if 'name="network_status"' not in form:
    errors.append("form: network status select missing")
if "全部联网状态" not in pages["admin"]:
    errors.append("admin: network status filter missing")
if "联网状态分布" not in pages["stats"]:
    errors.append("stats: network distribution missing")
for text in (
    "/eeinvenotry/pc-stats/export.csv?mode=computer",
    "/eeinvenotry/pc-stats/export.csv?mode=software",
    "（全部）",
):
    if text not in pages["stats"]:
        errors.append("stats: missing export entry " + text)
if "（当前筛选）" not in pages["admin"]:
    errors.append("admin: export label missing filter hint")
for option in ("Windows XP", "Windows 7", "Windows 10", "Windows 11", "__other__"):
    if option not in form:
        errors.append(f"form: missing OS option {option}")

custom = dict(ROW, os_version="Windows Server 2019")
custom_form = pc_html.pc_form_page(
    TOKEN, SITE, SESSION, "张三", custom, [{}], prefix=PREFIX
)
if 'value="Windows Server 2019"' not in custom_form:
    errors.append("form: custom OS value not rendered")
if 'value="__other__" selected' not in custom_form:
    errors.append("form: custom OS should select the 其他 option")

for link in SITE_LINKS:
    if PREFIX + "/pc/" not in link["url"]:
        errors.append("admin: site link missing prefix")

if errors:
    print("PREFIX CHECK FAILED")
    for item in errors:
        print("-", item)
    raise SystemExit(1)

print("PC 模块前缀检查通过（%d 个页面）" % len(pages))
