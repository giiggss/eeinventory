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
GLOBAL_PATHS = {"/", "/summary", "/lab", "/pc-admin", "/logout", "/login"}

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
        [ROW, dict(ROW, id=2, machine_name="IOT000002", software=[], software_count=0)],
        "",
        2,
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
        [ROW],
        {},
        ["陈行实验室 3F"],
        1,
        0,
        0,
        SITE_LINKS,
        SESSION,
        PREFIX,
    ),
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
for text in ("Excel", "v2021", "永久 perpetual", "用途：数据处理", "供应商：Microsoft", "未登记软件"):
    if text not in site_page:
        errors.append(f"site: missing software detail {text}")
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
