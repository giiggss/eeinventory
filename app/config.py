"""Runtime configuration. Everything is overridable through environment variables."""

from __future__ import annotations

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value is not None and value != "" else default


DATA_DIR = os.path.abspath(_env("DATA_DIR", os.path.join(BASE_DIR, "data")))
DB_PATH = os.path.abspath(_env("DB_PATH", os.path.join(DATA_DIR, "app.db")))
SEED_PATH = os.path.abspath(_env("SEED_PATH", os.path.join(BASE_DIR, "seed", "seed.json")))

PORT = int(_env("PORT", "8000"))
HOST = _env("HOST", "0.0.0.0")
URL_PREFIX = _env("URL_PREFIX", "").strip()
PAGE_SIZE = int(_env("PAGE_SIZE", "50"))
TZ_OFFSET = float(_env("TZ_OFFSET", "8"))

ACCESS_PASSWORD = _env("ACCESS_PASSWORD", "change-me")
APP_SECRET = _env("APP_SECRET", "dev-secret-please-change")
SESSION_HOURS = int(_env("SESSION_HOURS", "12"))

LAB_OPERATOR_COOKIE = "lab_operator"
LAB_OPERATOR_MAX_AGE = 30 * 24 * 60 * 60
PC_OPERATOR_COOKIE = "pc_operator"
PC_OPERATOR_MAX_AGE = 30 * 24 * 60 * 60
PC_LICENSE_LABELS = {
    "perpetual": "永久 perpetual",
    "freeware": "免费 freeware",
    "subscription": "订阅 subscription",
}
PC_LICENSE_OPTIONS = list(PC_LICENSE_LABELS.items())
PC_NETWORK_LABELS = {
    "LAN": "LAN",
    "Internet": "Internet",
    "Offline": "Offline",
}
PC_NETWORK_OPTIONS = list(PC_NETWORK_LABELS.items())
PC_LICENSE_SHORT = {
    "perpetual": "永久",
    "freeware": "免费",
    "subscription": "订阅",
}
PC_SITES = [
    ("上海 ( 陈行公路2168)", "上海陈行"),
    ("Shenzhen (Dabao)", "深圳大宝"),
    ("Shanghai ( Jintang)", "上海金唐"),
]
PC_SITE_LABELS = dict(PC_SITES)
PC_OS_OPTIONS = ["Windows XP", "Windows 7", "Windows 10", "Windows 11"]

ASSET_OWNERS = ["UL", "Eurofins"]
DEVICE_STATUSES = ["使用中", "仓库", "已 retire"]
DOMAIN_VALUES = ["是", "否", "待确认"]
SOFTWARE_CATEGORIES = ["实验室软件", "仪器软件", "其他"]
UNASSIGNED_DEPARTMENT = "未分配部门"

UL_BATCH_VALUES = [
    item.strip()
    for item in _env("UL_BATCH_VALUES", "Wave0,Wave1,Wave2").split(",")
    if item.strip()
]
DEFAULT_UL_BATCH = UL_BATCH_VALUES[0] if UL_BATCH_VALUES else "Wave0"

HR_STATUSES = ["待确认", "已确认", "有疑问"]
HR_STATUS_LABELS = {
    "待确认": "待确认（Pending）",
    "已确认": "已确认（Confirmed）",
    "有疑问": "有疑问（Question）",
}
SITE_LABELS = {
    "Shanghai ( Jintang)": "上海金唐",
    "上海 ( 陈行公路2168)": "上海陈行",
    "Shenzhen (Dabao)": "深圳大宝",
}

ASSET_OWNER_LABELS = {"UL": "UL", "Eurofins": "Eurofins", "": "未填写（Not set）"}
DEVICE_STATUS_LABELS = {
    "使用中": "使用中（In use）",
    "仓库": "仓库（In stock）",
    "已 retire": "已 retire（Retired）",
    "": "未填写（Not set）",
}
DOMAIN_LABELS = {
    "是": "是（办公电脑 / Office PC）",
    "否": "否（非办公电脑 / Non-office PC）",
    "待确认": "待确认（To be confirmed）",
}
SOFTWARE_CATEGORY_LABELS = {
    "实验室软件": "实验室软件（Laboratory software）",
    "仪器软件": "仪器软件（Instrument software）",
    "其他": "其他（Other）",
}
DEVICE_CATEGORY_LABELS = {"笔记本": "笔记本（Laptop）", "台式机": "台式机（Desktop）"}
