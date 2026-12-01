"""一次跑完迁移、测试、AC 证据与 OpenAPI 导出，并把真实输出写成 docs/checks 下的日志。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CHECKS = ROOT / "docs" / "checks"
PY = sys.executable


def _secrets() -> list[str]:
    values = []
    for name in ("ACAD_PGPASSWORD", "ACAD_DATABASE_URL", "PGPASSWORD"):
        value = os.environ.get(name, "").strip()
        if value:
            values.append(value)
    return values


def redact(text: str) -> str:
    text = text.replace(str(ROOT), ".")
    for secret in _secrets():
        text = text.replace(secret, "<redacted>")
    text = re.sub(r"postgresql(?:\+\w+)?://\S+", "<dsn>", text)
    for name, label in (("ACAD_PGHOST", "<db-host>"), ("ACAD_PGPORT", "<db-port>")):
        value = os.environ.get(name, "").strip()
        if value:
            text = text.replace(value, label)
    return text


def run(command: list[str], log_name: str, title: str) -> int:
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    stdout = redact(completed.stdout or "").rstrip()
    stderr = redact(completed.stderr or "").rstrip()
    body = stdout
    if stderr:
        body = (body + "\n\n# stderr\n" + stderr).strip()
    lines = body.splitlines() if body else []
    stdout_lines = [line for line in stdout.splitlines() if line.strip()]
    last_line = stdout_lines[-1] if stdout_lines else (lines[-1] if lines else "")
    header = [
        f"# {title}",
        f"# command: python {' '.join(command[1:]) if len(command) > 1 else command[0]}",
        "# cwd: .",
        f"# started_at: {started}",
        f"# exit_code: {completed.returncode}",
        f"# last_line: {last_line}",
        "",
    ]
    (CHECKS / log_name).write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    print(f"[{log_name}] exit={completed.returncode} last_line={last_line}")
    return completed.returncode


def scrub_junit() -> None:
    """junit 由 pytest 写入，含运行主机名；统一替换成中性标记。"""
    path = CHECKS / "junit.xml"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'hostname="[^"]*"', 'hostname="pytest-runner"', text)
    path.write_text(text, encoding="utf-8")


def export_openapi() -> int:
    from fastapi.testclient import TestClient

    from app.main import create_app

    schema = create_app().openapi()
    (ROOT / "docs" / "openapi.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[openapi.json] paths={len(schema['paths'])}")
    return 0


def main() -> int:
    CHECKS.mkdir(parents=True, exist_ok=True)
    codes = {
        "alembic-upgrade.log": run([PY, "scripts/prepare_db.py"], "alembic-upgrade.log", "建库 + Alembic 迁移 + 结构自检"),
        "pytest.log": run(
            [PY, "-m", "pytest", "-p", "no:asyncio", "-o", "addopts=", "-q", "--junitxml=docs/checks/junit.xml"],
            "pytest.log",
            "pytest 全量用例",
        ),
        "ac.log": run([PY, "tools/ac_evidence.py"], "ac.log", "AC1 / AC2 / AC3 / 审计证据"),
    }
    scrub_junit()
    codes["openapi.json"] = export_openapi()
    failed = [name for name, code in codes.items() if code != 0]
    print("RESULT:", "PASS" if not failed else f"FAIL {failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
