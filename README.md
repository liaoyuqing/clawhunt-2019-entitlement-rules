# 学院会籍权益规则接口（工单 2019）

会员空间平台的「会籍档位权益门数规则」配置接口：管理员按会员等级配置每期可预约课程门数，启用后同一等级只保留一条生效规则，余额按当前规则与只追加的扣减流水计算。

- 接口前缀：`/api/admin/academy/entitlement-rules`
- 技术栈：Python 3.11 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16 / Redis（本模块不写缓存，未使用）
- 交付物：接口代码、接口测试、证据日志、本 README

## 一、目录结构

```
app/
  main.py                 应用装配（配置、连接池、字典、路由）
  config.py               只从环境变量读配置
  db.py                   引擎与会话工厂
  errors.py               404 / 403 / 409 的统一错误体
  models.py               三张表与约束、部分唯一索引
  schemas.py              请求 / 响应模型
  security.py             S2-IAM 桩：租户头、角色到权限
  services/entitlements.py 创建、启用、停用、分组列表、余额、审计
  api/admin.py            管理接口
  api/internal.py         S2-CRM 字典桩（与真实接口同路径）
  integrations/crm_dict.py 字典客户端（内置桩 / HTTP 两种实现）
alembic/versions/0001_entitlement_rules.py  建表、索引、触发器
scripts/prepare_db.py     建库 + 迁移 + 结构自检
tests/                    79 条 pytest 用例
tools/ac_evidence.py      AC1 / AC2 / AC3 / 审计证据
tools/run_checks.py       一条命令跑完迁移、测试、证据、OpenAPI
docs/checks/              机器可读日志（pytest / alembic / ac1 / ac2 / ac3 / audit）
docs/openapi.json         导出的 OpenAPI 契约
```

## 二、依赖与运行环境

必需：Python 3.11+、PostgreSQL 16（`gen_random_uuid`、JSONB、部分唯一索引、plpgsql 触发器）。

环境变量（代码里不留任何连接串与口令）：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `ACAD_DATABASE_URL` | 二选一 | 完整 DSN；设置后优先使用 |
| `ACAD_PGHOST` / `ACAD_PGPORT` / `ACAD_PGUSER` / `ACAD_PGPASSWORD` / `ACAD_PGDATABASE` | 二选一 | 分段拼装 DSN；库名必填，无默认值，未设置即报 `ConfigError` |
| `ACAD_ADMIN_DATABASE` | 是 | 建库时连的维护库，必填，无默认值，不猜库名 |
| `ACAD_TIMEZONE` | 否 | 服务端时区，默认 `Asia/Shanghai`，用于判定「不早于今天」 |
| `CRM_DICT_BASE_URL` | 否 | 设置后走真实 S2-CRM 字典接口，未设置用内置桩 |
| `CRM_DICT_TIMEOUT` | 否 | 字典请求超时秒数，默认 2 |

安装依赖：

```powershell
python -m pip install -r requirements.txt
```

预期末行形如 `Successfully installed alembic-1.13.3 ...`（已装过的包显示 `Requirement already satisfied`）。

建库、迁移与自检：

```powershell
python scripts/prepare_db.py
```

真实输出：

```
database: clawhunt2019c created
migration: head applied
table: academy_entitlement_rule [ok]
table: academy_entitlement_rule_audit [ok]
table: academy_entitlement_deduction [ok]
index: uq_acad_entitlement_rule_active_level ok
READY
```

再次执行时首行变为 `database: clawhunt2019c already exists`，其余不变。迁移执行记录见 `docs/checks/alembic-upgrade.log`。

分段变量缺 `ACAD_PGDATABASE`（或 `ACAD_ADMIN_DATABASE`）时不会回退到任何同名校验库，进程启动即 `ConfigError: 环境变量 ACAD_PGDATABASE 未设置`，避免误连别的环境里同名库。

启动服务（端口按部署需要指定，日志里不会出现具体地址）：

```powershell
python -m uvicorn app.main:app
```

健康检查：`GET /healthz` 返回 `{"status": "ok"}`。

也可以用仓库里的 `docker-compose.yml` 起一个带 pgvector 的 PostgreSQL 16；启动前先在 shell 里设置 `POSTGRES_PASSWORD`。本机没有 Docker，compose 未实跑，全部用例走的是既有 PostgreSQL 16.16 实例，结论不受影响。

## 三、测试

```powershell
python -m pytest -q
```

真实末行：`79 passed in 113.17s`（2026-12-01 本机实测，完整输出见 `docs/checks/pytest.log`；耗时随机器与库负载变化，只作量级参考）。

- 测试库与运行时同库（`ACAD_DATABASE_URL` / `ACAD_PG*` 指向专用库），每个用例前 `TRUNCATE` 三张表，互不残留。
- 会话级夹具先执行 `alembic upgrade head`，用例面对的是真实迁移后的结构。
- 用例覆盖：配置 2、结构约束 14、字典 6、新建校验 14、分组列表 5、启用事务与 AC1 9、AC2 余额 9、AC3 权限 11、审计 4、租户隔离 5，合计 79。

一条命令产出全部证据：

```powershell
python tools/run_checks.py
```

它会依次跑迁移、全量用例、AC 证据、OpenAPI 导出，日志写在 `docs/checks/`，末行 `RESULT: PASS` 表示四项全绿。

## 四、接口

所有接口都要带四个头（S2-IAM 桩，详见第六节）：

`X-User-Id`、`X-Roles`（逗号分隔）、`X-Org-Id`、`X-Site-Id`（后两个为 UUID）。

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/admin/academy/entitlement-rules` | `academy.entitlement.read` | 按会员等级分组，每组给当前生效规则与历史规则 |
| POST | `/api/admin/academy/entitlement-rules` | `academy.entitlement.config` | 新建规则，落库为 inactive 草稿 |
| POST | `/api/admin/academy/entitlement-rules/{id}/activate` | `academy.entitlement.config` | 启用；同等级原 active 在同一事务内置为 inactive |
| POST | `/api/admin/academy/entitlement-rules/{id}/deactivate` | `academy.entitlement.config` | 停用本条 |
| GET | `/api/admin/academy/entitlement-rules/balance` | `academy.entitlement.read` | `membership_level`、`used`（可选）、`term`（可选）→ quota / used / remaining |
| GET | `/api/admin/academy/entitlement-rules/{id}/audit` | `academy.entitlement.read` | 变更审计，按时间倒序 |

新建请求体：

```json
{
  "membership_level": "vip",
  "courses_per_term": 12,
  "applies_to_categories": ["企业管理", "领导力"],
  "effective_from": "2026-12-01"
}
```

校验规则与错误：

- 会员等级必须命中 CRM 字典（内置桩为 basic / standard / premium / vip / strategic），否则 422，`loc` 指向 `body.membership_level`。
- `courses_per_term` 0–50（库层 CHECK 同值兜底），越界 422。
- `applies_to_categories` 至少 1 个、最多 20 个，逐项去空白、去重，空串或超长 422。
- `effective_from` 不早于服务端时区的今天，否则 422，`loc` 指向 `body.effective_from`。
- 启用已生效规则 409 `rule_already_active`；停用已停用规则 409 `rule_already_inactive`；跨租户或不存在 404 `rule_not_found`；等级没有生效规则时余额 404 `no_active_rule`。

## 五、数据模型与关键约束

三张表都含统一七列：`id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。

1. `academy_entitlement_rule`：`membership_level`、`courses_per_term`（0–50 CHECK）、`applies_to_categories`（JSONB，数组且长度 >= 1）、`effective_from`（DATE）、`status`（active / inactive）。
2. `academy_entitlement_rule_audit`：`rule_id`、`action`（create / activate / deactivate）、`before_state`、`after_state`、`actor_id`、`actor_roles`。
3. `academy_entitlement_deduction`：只追加的门数流水，`deduct_count`、`term`、`quota_snapshot`、`source`、`occurred_at`；迁移里装了 `BEFORE UPDATE OR DELETE` 触发器，改删一律报 `academy_entitlement_deduction is append-only`。

同等级唯一性由部分唯一索引兜底：

```sql
CREATE UNIQUE INDEX uq_acad_entitlement_rule_active_level
    ON academy_entitlement_rule (org_id, site_id, membership_level)
    WHERE status = 'active' AND deleted_at IS NULL;
```

余额口径 `remaining = max(0, quota - used)`：新规则 quota 小于已用门数时返回 0，不返回负数；换规则只影响后续计算，已发生流水与其 `quota_snapshot` 不改写。

## 六、对外依赖的对接点

- **S2-IAM**：`app/security.py` 只认 `X-User-Id` / `X-Roles` / `X-Org-Id` / `X-Site-Id` 四个头，角色到权限的映射在 `ROLE_PERMISSIONS`。接真实 IAM 时由网关验 token 后注入同名头，或把 `get_principal()` 换成 JWT 解析，其余代码不变。
- **S2-CRM**：`app/integrations/crm_dict.py`。真实接口为 `GET /internal/dict/membership-levels`，返回 `{"levels":[{"code","name","order"}]}`；设置 `CRM_DICT_BASE_URL` 后走 HTTP，否则用同构的内置桩（同时由 `app/api/internal.py` 暴露，便于联调）。字典不可用时写操作返回 503，列表接口降级返回（`level_name` 为空），不会把未知等级当合法值。

## 七、证据与复现

| 文件 | 内容 |
| --- | --- |
| `docs/checks/alembic-upgrade.log` | 建库、迁移、结构自检的真实输出与退出码 |
| `docs/checks/pytest.log` | 79 条用例全文，末行 passed |
| `docs/checks/junit.xml` | JUnit 机器可读结果 |
| `docs/checks/ac1-active.log` | AC1：二次启用后库内 active 计数为 1、旧规则 inactive |
| `docs/checks/ac2-remaining.log` | AC2：quota 3 / used 5 → remaining 0 |
| `docs/checks/ac3-forbidden.log` | AC3：运营专员 403、运营主管 200 对照 |
| `docs/checks/audit.log` | 审计的 before / after 快照 |
| `docs/checks/ac-summary.json` | 26 项 AC 断言的机器可读汇总 |
| `docs/openapi.json` | OpenAPI 契约 |

所有日志由 `tools/run_checks.py` 现跑生成，头部固定写 command / cwd / exit_code / last_line，不含连接串、口令与主机地址。

## 八、已知限制

- 本模块不写 Redis 缓存，规则读多写少但量级很小，直接查库；后续要加缓存时不改接口契约。
- `docker-compose.yml` 未在本机实跑（本机无 Docker），实际验证走既有 PostgreSQL 16.16 实例。
- 余额的 `used` 允许由调用方显式传入（课程预约侧未上线前的联调口径）；正式链路应只传 `term`，由流水表汇总。
- 未提供批量导入与规则复制接口，本期范围只有单条增改启停。