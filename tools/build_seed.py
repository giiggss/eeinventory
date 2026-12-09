"""Build normalized seed data from the source workbook.

Run locally (requires openpyxl):
    python tools/build_seed.py

Output: seed/seed.json
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import zipfile

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_ZIP = os.path.join(
    ROOT, "source", "RE__Eurofins_EE_IT_assets_owner_and_application_list_.zip"
)
OUT_PATH = os.path.join(ROOT, "seed", "seed.json")

MASTER_FILE = "304台EE China Computers.xlsx"
MASTER_SHEET = "304台"
EMPLOYEE_FILES = [
    "E&E China - Shanghai(Chenhang) All Users_.xlsx",
    "E&E China - Shanghai(Jintang) All Users_.xlsx",
    "E&E China - Shenzhen (Dabao) All Users.xlsx",
]
HELPER_HEADERS = {"名字重复次数"}


def clean(value):
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def as_id(value):
    text = clean(value)
    if text.endswith(".0"):
        text = text[:-2]
    return text


def norm_header(value):
    return clean(value)


def read_sheet(zf, filename, sheet_name=None):
    wb = openpyxl.load_workbook(io.BytesIO(zf.read(filename)), data_only=True)
    ws = wb[sheet_name] if sheet_name else wb.active
    rows = list(ws.iter_rows(values_only=True))
    headers = [norm_header(h) for h in rows[0]]
    records = []
    for row in rows[1:]:
        if all(v is None or str(v).strip() == "" for v in row):
            continue
        records.append(dict(zip(headers, row)))
    return headers, records


def build_devices(zf):
    wb = openpyxl.load_workbook(io.BytesIO(zf.read(MASTER_FILE)), data_only=True)
    master = list(wb[MASTER_SHEET].iter_rows(values_only=True))
    master_headers = [norm_header(h) for h in master[0]]

    not_replaced = set()
    for sheet in wb.sheetnames[1:]:
        for row in list(wb[sheet].iter_rows(values_only=True))[1:]:
            if row and clean(row[0]):
                not_replaced.add(clean(row[0]))

    devices = []
    software = []
    for row in master[1:]:
        raw = dict(zip(master_headers, row))
        serial = clean(raw.get("Serial Number"))
        if not serial:
            continue
        name = clean(raw.get("AD Computers"))
        formfactor = clean(raw.get("Formfactor"))
        if formfactor == "Notebook":
            category = "笔记本"
        elif formfactor == "Desktop":
            category = "台式机"
        else:
            dtype = clean(raw.get("Device Type")).lower()
            category = "笔记本" if ("laptop" in dtype or dtype == "lap") else "台式机"

        preserved = {}
        for key, value in raw.items():
            if not key or key in HELPER_HEADERS or key.lower().startswith("vlookup"):
                continue
            preserved[key] = clean(value)

        devices.append(
            {
                "serial": serial,
                "device_name": name,
                "model": clean(raw.get("Model")),
                "manufacturer": clean(raw.get("Manufacturer")),
                "device_type": clean(raw.get("Device Type")),
                "device_category": category,
                "formfactor": formfactor,
                "site_code": clean(raw.get("Site_Code")),
                "site_name": clean(raw.get("Site Name")),
                "city": clean(raw.get("City")),
                "department": clean(raw.get("Department")),
                "location": clean(raw.get("Location")),
                "current_user": clean(raw.get("Current User (PUID)")),
                "employee_name": clean(raw.get("Employee Name")),
                "ul_id": as_id(raw.get("UL ID")),
                "warranty_status": clean(raw.get("WarrantyStatus")),
                "warranty_start": clean(raw.get("StartDate")),
                "warranty_end": clean(raw.get("EndDate")),
                "warranty_years": clean(raw.get("Warranty Years")),
                "processor": clean(raw.get("Processor")),
                "memory": clean(raw.get("Memory")),
                "harddrive": clean(raw.get("HardDrive")),
                "is_shared": 1 if "shared" in clean(raw.get("Device Type")).lower() else 0,
                "replacement_status": "未更换" if name in not_replaced else "已更换",
                "raw": preserved,
            }
        )

        # Initial software records come from the legacy column, when it has real values.
        software_cell = clean(raw.get("Specific Software installed"))
        if software_cell and software_cell.upper() not in {"N", "NO", "NONE", "NA", "N/A", "无"}:
            for item in split_software(software_cell):
                category_name = "其他"
                low = item.lower()
                if "仪器" in item or "instrument" in low:
                    category_name = "仪器软件"
                elif "实验室" in item or "lab" in low:
                    category_name = "实验室软件"
                software.append(
                    {
                        "device_serial": serial,
                        "name": item,
                        "version": "",
                        "category": category_name,
                        "source": "import",
                    }
                )
    return devices, software


def split_software(text):
    normalized = text.replace("\r", "\n")
    for sep in ["；", ";", "、"]:
        normalized = normalized.replace(sep, "\n")
    parts = []
    for line in normalized.split("\n"):
        for piece in line.split(","):
            item = piece.strip()
            if item:
                parts.append(item)
    return parts


def build_employees(zf):
    batch_values = [
        item.strip()
        for item in os.environ.get("UL_BATCH_VALUES", "Wave0,Wave1,Wave2").split(",")
        if item.strip()
    ]
    default_batch = batch_values[0] if batch_values else "Wave0"
    employees = []
    seen = set()
    for filename in EMPLOYEE_FILES:
        headers, records = read_sheet(zf, filename)
        wave_header = next((h for h in headers if h.startswith("在Wave0")), "")
        for raw in records:
            user_id = as_id(raw.get("User ID"))
            if not user_id or user_id in seen:
                continue
            seen.add(user_id)
            wave_flag = clean(raw.get(wave_header)) if wave_header else ""
            employees.append(
                {
                    "user_id": user_id,
                    "employee_number": as_id(raw.get("Employee number")),
                    "name": clean(raw.get("Preferred Name")),
                    "first_name": clean(raw.get("First name")),
                    "last_name": clean(raw.get("Last name")),
                    "title": clean(raw.get("Title")),
                    "employee_type": clean(raw.get("Employee Type")),
                    "manager": clean(raw.get("Manager")),
                    "status_date": clean(raw.get("Status Date")),
                    "location": clean(raw.get("Location")),
                    "email": clean(raw.get("Email")),
                    "business_unit": clean(raw.get("Business Unit")),
                    "company": clean(raw.get("Company")),
                    "department_raw": clean(raw.get("Department")),
                    "organization": clean(raw.get("Organization")),
                    "vip": clean(raw.get("VIP")),
                    "projected_end_date": clean(raw.get("Projected End Date")),
                    "wave_flag": wave_flag,
                    "ul_batch": default_batch if wave_flag == "Yes" else "",
                    "raw": {k: clean(v) for k, v in raw.items() if k},
                }
            )
    return employees


def main():
    with zipfile.ZipFile(SOURCE_ZIP) as zf:
        devices, software = build_devices(zf)
        employees = build_employees(zf)

    payload = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "source": os.path.basename(SOURCE_ZIP),
        "devices": devices,
        "employees": employees,
        "software": software,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)

    print(
        json.dumps(
            {
                "output": OUT_PATH,
                "devices": len(devices),
                "employees": len(employees),
                "software": len(software),
                "not_replaced": sum(1 for d in devices if d["replacement_status"] == "未更换"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
