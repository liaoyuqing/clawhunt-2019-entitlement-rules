# 证据目录

全部文件由 `python tools/run_checks.py` 现跑生成，`tools/ac_evidence.py` 单独生成 ac1–ac3 与 audit。

| 文件 | 生成方式 |
| --- | --- |
| alembic-upgrade.log | `python scripts/prepare_db.py` |
| pytest.log / junit.xml | `python -m pytest -o addopts= -q --junitxml=docs/checks/junit.xml` |
| ac1-active.log / ac2-remaining.log / ac3-forbidden.log / audit.log / ac-summary.json | `python tools/ac_evidence.py` |

日志头部固定四行：command、cwd、exit_code、last_line；正文不含连接串、口令与主机地址。
