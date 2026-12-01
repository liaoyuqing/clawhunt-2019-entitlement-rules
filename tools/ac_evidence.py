"""AC1 / AC2 / AC3 与审计的可复跑证据：python tools/ac_evidence.py，产物落在 docs/checks。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import build_engine  # noqa: E402
from app.main import create_app  # noqa: E402

RULES = "/api/admin/academy/entitlement-rules"
CHECKS = ROOT / "docs" / "checks"
TABLES = (
    "academy_entitlement_rule",
    "academy_entitlement_rule_audit",
    "academy_entitlement_deduction",
)

ORG_ID = "11111111-1111-4111-8111-111111111111"
SITE_ID = "22222222-2222-4222-8222-222222222222"
DIRECTOR = {
    "X-User-Id": "u-ops-director",
    "X-Roles": "academy_director",
    "X-Org-Id": ORG_ID,
    "X-Site-Id": SITE_ID,
}
SPECIALIST = {
    "X-User-Id": "u-ops-specialist",
    "X-Roles": "academy_specialist",
    "X-Org-Id": ORG_ID,
    "X-Site-Id": SITE_ID,
}
FIELDS = "AC | 检查项 | 期望 | 实测 | 证据文件"


class Recorder:
    def __init__(self, name: str, title: str) -> None:
        self.name = name
        self.title = title
        self.lines: list[str] = []
        self.failed = 0
        self.checks: list[dict] = []

    def check(self, item: str, expected: object, actual: object) -> None:
        ok = expected == actual
        if not ok:
            self.failed += 1
        self.checks.append(
            {"item": item, "expected": expected, "actual": actual, "pass": ok}
        )
        self.lines.append(f"{self.name} | {item} | {expected} | {actual} | {self.filename()}")

    def note(self, message: str) -> None:
        self.lines.append(f"# {message}")

    def slug(self) -> str:
        return {
            "AC1": "active",
            "AC2": "remaining",
            "AC3": "forbidden",
            "AUDIT": "audit",
        }[self.name]

    def filename(self) -> str:
        """AC 证据文件名：ac1-active.log / ac2-remaining.log / ac3-forbidden.log / audit.log。"""
        if self.name == "AUDIT":
            return "audit.log"
        return f"{self.name.lower()}-{self.slug()}.log"

    def write(self) -> None:
        CHECKS.mkdir(parents=True, exist_ok=True)
        generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
        header = [
            f"# {self.name} {self.title}",
            f"# generated_at: {generated}",
            "# command: python tools/ac_evidence.py",
            "# app: FastAPI / SQLAlchemy 2 / PostgreSQL 16",
            f"# fields: {FIELDS}",
            "",
        ]
        footer = ["", f"RESULT: {'PASS' if self.failed == 0 else 'FAIL'}", ""]
        target = CHECKS / self.filename()
        target.write_text("\n".join(header + self.lines + footer), encoding="utf-8")


def reset(engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE"))


def rule_payload(**overrides) -> dict:
    body = {
        "membership_level": "vip",
        "courses_per_term": 12,
        "applies_to_categories": ["企业管理"],
        "effective_from": datetime.now().astimezone().date().isoformat(),
    }
    body.update(overrides)
    return body


def create(client: TestClient, headers: dict, **overrides) -> dict:
    response = client.post(RULES, json=rule_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def active_count(engine, level: str) -> int:
    with engine.connect() as connection:
        return connection.execute(
            text(
                """
                SELECT count(*) FROM academy_entitlement_rule
                WHERE membership_level = :level AND status = 'active' AND deleted_at IS NULL
                """
            ),
            {"level": level},
        ).scalar_one()


def evidence_ac1(client: TestClient, engine) -> Recorder:
    recorder = Recorder("AC1", "同一等级启用新规则后只有 1 条 active")
    first = create(client, DIRECTOR, courses_per_term=8)
    recorder.check("第一次启用状态码", 200, client.post(f"{RULES}/{first['id']}/activate", headers=DIRECTOR).status_code)
    second = create(client, DIRECTOR, courses_per_term=16)
    second_response = client.post(f"{RULES}/{second['id']}/activate", headers=DIRECTOR)
    recorder.check("第二次启用状态码", 200, second_response.status_code)
    recorder.check("库内 vip active 条数", 1, active_count(engine, "vip"))
    listing = client.get(RULES, headers=DIRECTOR).json()
    group = [item for item in listing if item["membership_level"] == "vip"][0]
    recorder.check("列表 active_count", 1, group["active_count"])
    recorder.check("列表 active_rule 指向新规则", second["id"], group["active_rule"]["id"])
    recorder.check(
        "旧规则在历史里的状态",
        "inactive",
        [item["status"] for item in group["history"] if item["id"] == first["id"]][0],
    )
    recorder.note("检查项 AC1 由 tests/test_activate.py::test_ac1_second_activation_leaves_single_active_rule 覆盖")
    recorder.write()
    return recorder


def evidence_ac2(client: TestClient, engine) -> Recorder:
    recorder = Recorder("AC2", "新 quota 小于已用门数时 remaining 返回 0")
    reset(engine)
    rule = create(client, DIRECTOR, courses_per_term=3)
    client.post(f"{RULES}/{rule['id']}/activate", headers=DIRECTOR)
    response = client.get(
        f"{RULES}/balance",
        params={"membership_level": "vip", "used": 5},
        headers=DIRECTOR,
    )
    body = response.json()
    recorder.check("余额接口状态码", 200, response.status_code)
    recorder.check("quota", 3, body["quota"])
    recorder.check("used", 5, body["used"])
    recorder.check("remaining", 0, body["remaining"])
    recorder.check("remaining 是否被截到 0（不出现负数）", True, body["remaining"] == 0)
    recorder.check("over_quota", True, body["over_quota"])
    recorder.note("手工算式 3 - 5 = -2，接口按 max(0, quota - used) 返回 0")
    recorder.note("检查项 AC2 由 tests/test_balance.py::test_ac2_remaining_is_zero_when_used_exceeds_quota 覆盖")
    recorder.write()
    return recorder


def evidence_ac3(client: TestClient, engine) -> Recorder:
    recorder = Recorder("AC3", "运营专员调用 activate 返回 403（运营主管 200 对照）")
    reset(engine)
    rule = create(client, DIRECTOR, courses_per_term=10)
    response = client.post(f"{RULES}/{rule['id']}/activate", headers=SPECIALIST)
    detail = response.json()["detail"]
    recorder.check("运营专员 activate 状态码", 403, response.status_code)
    recorder.check("错误码", "forbidden", detail["code"])
    recorder.check("缺少的权限", "academy.entitlement.config", detail["required_permission"])
    recorder.check("调用方角色", ["academy_specialist"], detail["roles"])
    recorder.check("专员调用后库内 active 条数（保持不变）", 0, active_count(engine, "vip"))
    director_response = client.post(f"{RULES}/{rule['id']}/activate", headers=DIRECTOR)
    recorder.check("运营主管 activate 状态码（对照）", 200, director_response.status_code)
    recorder.check("主管调用后库内 active 条数", 1, active_count(engine, "vip"))
    recorder.note("检查项 AC3 由 tests/test_permissions.py::test_ac3_specialist_activation_is_forbidden 覆盖")
    recorder.write()
    return recorder


def evidence_audit(client: TestClient, engine) -> Recorder:
    recorder = Recorder("AUDIT", "每次变更写审计日志并记录变更前后值")
    reset(engine)
    rule = create(client, DIRECTOR, courses_per_term=9)
    client.post(f"{RULES}/{rule['id']}/activate", headers=DIRECTOR)
    rows = client.get(f"{RULES}/{rule['id']}/audit", headers=DIRECTOR).json()
    ordered = list(reversed(rows))
    recorder.check("审计条数", 2, len(rows))
    recorder.check("动作顺序", ["create", "activate"], [row["action"] for row in ordered])
    recorder.check("create 的 before_state", None, ordered[0]["before_state"])
    recorder.check("create 的 after_state.status", "inactive", ordered[0]["after_state"]["status"])
    recorder.check("activate 的 before_state.status", "inactive", ordered[1]["before_state"]["status"])
    recorder.check("activate 的 after_state.status", "active", ordered[1]["after_state"]["status"])
    recorder.check("审计里的操作人", "u-ops-director", ordered[1]["actor_id"])
    recorder.note("activate 快照: " + json.dumps(ordered[1]["after_state"], ensure_ascii=False))
    recorder.write()
    return recorder


def main() -> int:
    engine = build_engine(get_settings())
    client = TestClient(create_app(), raise_server_exceptions=False)
    reset(engine)
    recorders = [
        evidence_ac1(client, engine),
        evidence_ac2(client, engine),
        evidence_ac3(client, engine),
        evidence_audit(client, engine),
    ]
    summary = {recorder.name: recorder.checks for recorder in recorders}
    (CHECKS / "ac-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    failed = sum(recorder.failed for recorder in recorders)
    total = sum(len(recorder.checks) for recorder in recorders)
    print(f"evidence checks: {total} total, {failed} failed")
    for recorder in recorders:
        print(f"{recorder.name}: {'PASS' if recorder.failed == 0 else 'FAIL'} ({len(recorder.checks)} checks)")
    engine.dispose()
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
