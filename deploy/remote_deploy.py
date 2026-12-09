"""Build and deploy the app to a remote Docker Engine over its HTTP API.

No Docker CLI is required. All parameters come from environment variables:

    DOCKER_API_URL   default http://192.168.1.89:2375
    IMAGE_NAME       default ee-pc-inventory:1.0
    CONTAINER_NAME   default ee-pc-inventory
    HOST_PORT        default 18089
    DATA_VOLUME      default ee-pc-inventory-data
    ACCESS_PASSWORD  required
    APP_SECRET       optional, generated when missing

Usage:
    python deploy/remote_deploy.py
"""

from __future__ import annotations

import io
import json
import os
import secrets
import sys
import tarfile
import tempfile
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DOCKER_API_URL = os.environ.get("DOCKER_API_URL", "http://192.168.1.89:2375").rstrip("/")
IMAGE_NAME = os.environ.get("IMAGE_NAME", "ee-pc-inventory:1.0")
CONTAINER_NAME = os.environ.get("CONTAINER_NAME", "ee-pc-inventory")
HOST_PORT = int(os.environ.get("HOST_PORT", "18089"))
DATA_VOLUME = os.environ.get("DATA_VOLUME", "ee-pc-inventory-data")
ACCESS_PASSWORD = os.environ.get("ACCESS_PASSWORD", "")
APP_SECRET = os.environ.get("APP_SECRET", "") or secrets.token_hex(32)

API_VERSION = "v1.45"
API = f"{DOCKER_API_URL}/{API_VERSION}"


def fail(message):
    print("ERROR: " + message)
    sys.exit(1)


def build_context() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name in ["Dockerfile"]:
            tar.add(os.path.join(ROOT, name), arcname=name)
        for folder in ["app", "seed"]:
            base = os.path.join(ROOT, folder)
            for current, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for filename in files:
                    if filename.endswith(".pyc"):
                        continue
                    full = os.path.join(current, filename)
                    arcname = os.path.relpath(full, ROOT).replace(os.sep, "/")
                    tar.add(full, arcname=arcname)
    return buffer.getvalue()


def docker_version():
    response = requests.get(f"{DOCKER_API_URL}/version", timeout=10)
    response.raise_for_status()
    info = response.json()
    print(f"Docker Engine {info.get('Version')} (API {info.get('ApiVersion')})")
    return info


def build_image(context: bytes):
    print(f"Building image {IMAGE_NAME} ...")
    response = requests.post(
        f"{API}/build",
        params={"t": IMAGE_NAME, "dockerfile": "Dockerfile", "rm": "1", "forcerm": "1"},
        data=context,
        headers={"Content-Type": "application/x-tar"},
        timeout=600,
        stream=True,
    )
    if response.status_code >= 400:
        fail(f"build request failed: {response.status_code} {response.text[:500]}")

    error = None
    for raw in response.iter_lines():
        if not raw:
            continue
        line = raw.decode("utf-8", errors="replace")
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "error" in event:
            error = event.get("error")
        elif "stream" in event:
            text = event["stream"].strip()
            if text:
                print("  " + text)
    if error:
        fail("image build failed: " + error)
    print("Image build finished.")


def remove_existing_container():
    response = requests.get(f"{API}/containers/{CONTAINER_NAME}/json", timeout=10)
    if response.status_code == 404:
        return
    response.raise_for_status()
    state = response.json().get("State", {})
    if state.get("Running"):
        print(f"Stopping existing container {CONTAINER_NAME} ...")
        requests.post(f"{API}/containers/{CONTAINER_NAME}/stop", params={"t": "10"}, timeout=30)
    print(f"Removing existing container {CONTAINER_NAME} ...")
    requests.delete(f"{API}/containers/{CONTAINER_NAME}", params={"force": "1"}, timeout=30)


def ensure_volume():
    response = requests.post(
        f"{API}/volumes/create", json={"Name": DATA_VOLUME}, timeout=15
    )
    if response.status_code not in (200, 201, 409):
        fail(f"volume create failed: {response.status_code} {response.text[:300]}")


def run_container():
    payload = {
        "Image": IMAGE_NAME,
        "Env": [
            "ACCESS_PASSWORD=" + ACCESS_PASSWORD,
            "APP_SECRET=" + APP_SECRET,
            "DATA_DIR=/data",
            "SEED_PATH=/app/seed/seed.json",
            "TZ_OFFSET=8",
        ],
        "ExposedPorts": {"8000/tcp": {}},
        "HostConfig": {
            "PortBindings": {"8000/tcp": [{"HostPort": str(HOST_PORT)}]},
            "Binds": [f"{DATA_VOLUME}:/data"],
            "RestartPolicy": {"Name": "unless-stopped"},
        },
        "Labels": {"app": CONTAINER_NAME},
    }
    response = requests.post(
        f"{API}/containers/create",
        params={"name": CONTAINER_NAME},
        json=payload,
        timeout=30,
    )
    if response.status_code >= 400:
        fail(f"container create failed: {response.status_code} {response.text[:500]}")
    container_id = response.json()["Id"]
    print(f"Created container {CONTAINER_NAME} ({container_id[:12]})")
    response = requests.post(f"{API}/containers/{container_id}/start", timeout=30)
    if response.status_code >= 400:
        fail(f"container start failed: {response.status_code} {response.text[:500]}")
    return container_id


def wait_health(host: str):
    url = f"http://{host}:{HOST_PORT}/healthz"
    print(f"Waiting for {url} ...")
    deadline = time.time() + 60
    last_error = ""
    while time.time() < deadline:
        try:
            response = requests.get(url, timeout=3)
            if response.status_code == 200 and response.json().get("status") == "ok":
                print("Health check passed: " + response.text)
                return
            last_error = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            last_error = str(exc)
        time.sleep(2)
    fail(f"health check did not pass: {last_error}")


def main():
    if not ACCESS_PASSWORD:
        fail("ACCESS_PASSWORD is required")
    version = docker_version()
    build_image(build_context())
    remove_existing_container()
    ensure_volume()
    run_container()

    host = DOCKER_API_URL.split("://", 1)[-1].split(":", 1)[0]
    wait_health(host)

    volume = requests.get(f"{API}/volumes/{DATA_VOLUME}", timeout=10).json()
    print("")
    print("=" * 60)
    print(f"Access URL : http://{host}:{HOST_PORT}")
    print(f"Container  : {CONTAINER_NAME}")
    print(f"Image      : {IMAGE_NAME}")
    print(f"Host port  : {HOST_PORT} -> container 8000")
    print(f"Data volume: {DATA_VOLUME} ({volume.get('Mountpoint', 'unknown')})")
    print(f"Engine     : {version.get('Version')} / {version.get('ApiVersion')}")
    print("=" * 60)


if __name__ == "__main__":
    main()
