"""WSGI entry point with optional sub-path prefix support.

Run locally:

    URL_PREFIX=/eeinvenotry waitress-serve --listen=127.0.0.1:8000 wsgi:application

The application is a standard-library HTTP handler. This module adapts it to
WSGI (waitress/gunicorn) and rewrites generated links, redirects and cookie
paths so the same code can be mounted under a configurable URL prefix.
"""

from __future__ import annotations

import io
import re
import traceback
from email.message import Message
from types import SimpleNamespace

from app import config, db
from app.server import Handler

db.init()


def normalize_prefix(value: str) -> str:
    value = (value or "").strip()
    if not value or value == "/":
        return ""
    if not value.startswith("/"):
        value = "/" + value
    value = "/" + value.strip("/")
    return "" if value == "/" else value


def _headers_from_environ(environ) -> Message:
    headers = Message()
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            headers[key[5:].replace("_", "-").title()] = value
    if environ.get("CONTENT_TYPE"):
        headers["Content-Type"] = environ["CONTENT_TYPE"]
    if environ.get("CONTENT_LENGTH"):
        headers["Content-Length"] = environ["CONTENT_LENGTH"]
    return headers


class HandlerApp:
    """Minimal WSGI adapter around app.server.Handler."""

    def __init__(self, handler_cls=Handler):
        self.handler_cls = handler_cls

    def __call__(self, environ, start_response):
        method = (environ.get("REQUEST_METHOD") or "GET").upper()
        path = environ.get("PATH_INFO") or "/"
        query = environ.get("QUERY_STRING") or ""
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        body = environ["wsgi.input"].read(length) if length > 0 else b""

        handler = self.handler_cls.__new__(self.handler_cls)
        handler.command = method
        handler.path = path + (("?" + query) if query else "")
        handler.request_version = environ.get("SERVER_PROTOCOL", "HTTP/1.1")
        handler.requestline = f"{method} {handler.path} {handler.request_version}"
        handler.headers = _headers_from_environ(environ)
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.client_address = (environ.get("REMOTE_ADDR") or "127.0.0.1", 0)
        handler.server = SimpleNamespace(
            server_name=environ.get("SERVER_NAME") or "localhost",
            server_port=int(environ.get("SERVER_PORT") or 80),
        )
        handler.close_connection = True
        handler._headers_buffer = []
        if "ee.url_prefix" in environ:
            handler.url_prefix = environ["ee.url_prefix"]
        else:
            handler.url_prefix = config.URL_PREFIX

        try:
            if method == "POST":
                handler.do_POST()
            else:
                handler.do_GET()
        except Exception:
            traceback.print_exc()
            if not handler.wfile.getvalue():
                payload = "服务器内部错误，请稍后重试。".encode("utf-8")
                handler.send_response(500)
                handler.send_header("Content-Type", "text/plain; charset=utf-8")
                handler.send_header("Content-Length", str(len(payload)))
                handler.end_headers()
                handler.wfile.write(payload)

        return self._parse(handler.wfile.getvalue(), start_response)

    @staticmethod
    def _parse(raw, start_response):
        if not raw:
            start_response("500 Internal Server Error", [("Content-Type", "text/plain; charset=utf-8")])
            return [b"Internal Server Error"]
        head, _, payload = raw.partition(b"\r\n\r\n")
        lines = head.split(b"\r\n")
        parts = lines[0].decode("latin-1").split(" ", 2)
        status = " ".join(parts[1:]) if len(parts) > 1 else "200 OK"
        headers = []
        for line in lines[1:]:
            if b":" not in line:
                continue
            key, value = line.split(b":", 1)
            headers.append((key.decode("latin-1").strip(), value.decode("latin-1").strip()))
        start_response(status, headers)
        return [payload]


class PrefixMiddleware:
    """Strip the mount prefix and add it back to generated URLs."""

    def __init__(self, app, prefix=""):
        self.app = app
        self.prefix = normalize_prefix(prefix)

    def __call__(self, environ, start_response):
        header_prefix = normalize_prefix(
            (environ.get("HTTP_X_FORWARDED_PREFIX") or "").split(",")[0].strip()
        )
        prefix = header_prefix or self.prefix
        environ["ee.url_prefix"] = prefix
        path = environ.get("PATH_INFO") or "/"
        if prefix:
            environ["SCRIPT_NAME"] = prefix
            if path == prefix:
                environ["PATH_INFO"] = "/"
            elif path.startswith(prefix + "/"):
                environ["PATH_INFO"] = path[len(prefix):]
        proto = (environ.get("HTTP_X_FORWARDED_PROTO") or "").split(",")[0].strip()
        if proto:
            environ["wsgi.url_scheme"] = proto
        host = (environ.get("HTTP_X_FORWARDED_HOST") or "").split(",")[0].strip()
        if host:
            environ["HTTP_HOST"] = host

        captured = {}

        def capture(status, headers, exc_info=None):
            captured["status"] = status
            captured["headers"] = headers
            return lambda data: None

        body = b"".join(self.app(environ, capture))
        headers = list(captured.get("headers") or [])
        content_type = next(
            (value for key, value in headers if key.lower() == "content-type"), ""
        )
        if prefix and "text/html" in content_type.lower():
            text = body.decode("utf-8", "replace")

            def add_prefix(match):
                already = f'{match.group("attr")}={match.group("quote")}{prefix}/'
                if text[match.start():].startswith(already):
                    return match.group(0)
                return f'{match.group("attr")}={match.group("quote")}{prefix}/'

            text = re.sub(
                r'(?P<attr>href|action|src|data-edit-url)=(?P<quote>["\'])/(?!/)',
                add_prefix,
                text,
            )
            body = text.encode("utf-8")

        final_headers = []
        for key, value in headers:
            lower = key.lower()
            if lower == "location" and prefix:
                if value.startswith("/") and not (
                    value == prefix or value.startswith(prefix + "/")
                ):
                    value = prefix + value
            elif lower == "set-cookie" and prefix:
                if f"Path={prefix}/" not in value:
                    value = value.replace("Path=/", f"Path={prefix}/")
            elif lower == "content-length":
                value = str(len(body))
            final_headers.append((key, value))

        start_response(captured.get("status", "500 Internal Server Error"), final_headers)
        return [body]


application = PrefixMiddleware(HandlerApp(), config.URL_PREFIX)
