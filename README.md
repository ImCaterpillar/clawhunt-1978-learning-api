# 学院小程序「我的学习」接口

包内提供 FastAPI 路由、SQLAlchemy 数据查询、PostgreSQL 16 的 Alembic 迁移和复验用例。所有测试账户和数据都是虚构样例。

## 运行验证

使用 Python 3.11+ 与 PostgreSQL 16。若机器上装有多个版本，请将 `PG_BIN` 指向 PostgreSQL 16 的 `bin` 目录。以普通系统用户运行测试，临时 PostgreSQL 通过权限为 0700 的本地 Unix socket 提供服务。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export PG_BIN="$(pg_config --bindir)"
python run_proof.py -s
```

复跑实际启动临时空库、加载虚构数据并结束实例。真实数据库和迁移结果见 [PostgreSQL 复验](evidence/postgresql-check.txt)。另起 Uvicorn 实例的 HTTP 请求与独立计算对照见 [HTTP 复验](evidence/http-check.txt)。

## 接口契约

| 接口 | 查询参数 | 返回 |
| --- | --- | --- |
| `GET /api/mini/academy/me/learning` | `limit` 默认 20，取值 1–20。通过响应中的 `next_cursor` 续页。 | `upcoming`，有效会籍才返回 `history` 和 `summary`。 |
| `GET /api/mini/academy/me/applications` | 无。 | `items` 包含本人的全部未软删除训练营申请和当前状态，按申请时间倒序。 |

- `upcoming` 包含未开始的有效报名和录取项，按开课时间升序。同一活动在两个来源都有数据时只显示一次，保留录取状态。每项返回课程、期次、UTC 开课时间、场地、状态、可取消标记及 `event_id`。
- `history.items` 按签到时间及稳定记录 ID 倒序。未签到的记录排在末尾，按 ID 倒序，仍可跨页续读。每项包含课程、类别、签到时间、完成状态、学时、是否已评价和是否可评价。末页 `next_cursor` 为 `null`，格式错误的游标或越界 `limit` 返回 HTTP 422。
- `summary` 以当前会籍的起始时点到当前时点为统计范围。一条完成后的学习记录计为一门，以原始分钟求和后换算为小时并四舍五入到一位小数。权益会员额外收到 `quota` 和非负的 `remaining`，普通会员响应省略这两个键。
- 从未入会或会籍到期时，学习接口仅返回 `upcoming`。独立申请接口仍可读取本人的记录。鉴权由宿主依赖执行，验收使用 Bearer 测试凭据，无有效会话返回 HTTP 401。

两条接口均从已认证会话取得组织、会所和联系人标识，所有读取按这三项限定并过滤软删除。JSON 时间以 UTC RFC 3339 格式返回。同一次学习请求在同一个 PostgreSQL 只读快照里读取待课、会籍、历史和汇总。

## 接入 S3-MINI

宿主以 `ACADEMY_DATABASE_URL` 等环境变量配置 SQLAlchemy 同步 engine，调用 `app.include_router(create_router(engine, resolve_contact))`。路由工厂位于 `academy_learning.api`。将现有 S3-MINI 登录依赖包装为 `resolve_contact`，验会话后返回 `Principal(org_id, site_id, contact_id)`。本包测试入口与虚构 Bearer 数据位于 `tests/`。

| 本包读取模型 | 集成时接入的数据 |
| --- | --- |
| `academy_schedule` | 将有效报名和已录取训练营投影到同一活动标识，填入课程标题、期次、场地及活动模块的 `event_id`。报名来源提供 `registered`，录取来源提供 `accepted`。可取消标记由已有报名规则提供。用当前状态与软删除标记同步取消和撤回。 |
| `academy_learning_record` | 每条学院报名的学习记录映射一个稳定 UUID，以课期返回课程名和类别，将完成状态、签到时间及 `duration_min` 映射到对应字段。评价模块提供已评价和按当前时间窗判定的可评价状态。 |
| `academy_membership` | 从会籍或权益模块读取有效期、配额和已用数，结束时点不包含在有效期内。没有权益配额时存 NULL。 |
| `academy_application` | 将训练营申请和课期投影为同一会所下的申请 ID、名称、状态和申请时间。非会员来源使用服务端核实的线索与联系人映射，绑定到已认证主体。 |

迁移用于独立验收库。设置 `ACADEMY_DATABASE_URL` 后，可运行 `python -m alembic upgrade head`、`python -m alembic check`。合入主仓时将 revision 接至原迁移链，在集成方既有数据源上建立对应的查询映射或读模型。独立库的 `downgrade base` 会删除本包创建的表。
