#!/usr/bin/env python3
"""检查代码是否兼容 Python 3.10 语法（提交前自查）。

用法：
    python scripts/check_py310.py

说明：
- 先按 Python 3.10 的 grammar 做 AST 解析；
- 再额外检查 f-string 表达式中的反斜杠。该写法从 Python 3.12（PEP 701）
  才开始支持，Python 3.10/3.11 会直接报 SyntaxError；较新的解释器在
  ast.parse 时不一定会拦截，因此单独扫描。
"""

from __future__ import annotations

import ast
import pathlib
import sys

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "data",
    "logs",
    ".trae",
    ".idea",
    ".vscode",
}

ROOT = pathlib.Path(__file__).resolve().parents[1]


def fstring_issues(tree: ast.AST, source: str) -> list[tuple[int, str]]:
    issues: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        for value in node.values:
            if not isinstance(value, ast.FormattedValue):
                continue
            segment = ast.get_source_segment(source, value.value)
            if segment is None:
                continue
            if "\\" in segment:
                issues.append((value.lineno, "f-string 表达式内含反斜杠，Python 3.10 不支持"))
    return issues


def python_files():
    for path in sorted(ROOT.rglob("*.py")):
        if any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        yield path


def main() -> int:
    failures = 0
    checked = 0
    for path in python_files():
        checked += 1
        source = path.read_text(encoding="utf-8")
        relative = path.relative_to(ROOT)
        try:
            tree = ast.parse(source, filename=str(relative), feature_version=(3, 10))
        except SyntaxError as exc:
            print(f"{relative}:{exc.lineno}: {exc.msg}")
            failures += 1
            continue
        for line, message in fstring_issues(tree, source):
            print(f"{relative}:{line}: {message}")
            failures += 1

    if failures:
        print(f"\n发现 {failures} 处 Python 3.10 不兼容写法（已检查 {checked} 个文件）。")
        return 1
    print(f"Python 3.10 语法检查通过（已检查 {checked} 个文件）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
