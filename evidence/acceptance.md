# 验收对应表

| 条款 | 复验位置 | 通过条件 |
| --- | --- | --- |
| A 的令牌请求中没有 B 的记录 | `tests/test_learning_api.py` 中 `test_verified_principal_scopes_all_three_lists` | 请求携带 A 的虚构会话及 B 的联系人参数。两条路由仍仅返回 A 的待课 2 条、学习记录 4 条、申请 2 条。其他联系人、组织、会所的夹具均未进入响应，无有效会话为 HTTP 401。 |
| 150 分钟时汇总返回 2.5 | 同文件 `test_150_minutes_and_member_specific_entitlements` | 只把本会籍期完成的 60 与 90 分钟相加，回读 2 门、2.5 小时、配额 6、剩余 4。旧会籍、未完成与软删除不计入。普通会员省略两项权益字段。 |
| 非会员的汇总与历史为空 | 同文件 `test_nonmember_sees_only_upcoming_and_own_applications` 的两个参数场景 | 从未入会和会籍到期各请求一次。学习响应仅含 `upcoming`，各自仍在训练营申请接口收到本人一条。 |

另一次用 Uvicorn 和独立的 27 条虚构学习记录验证两个 GET 的绑定与 OpenAPI、同一活动的录取和报名去重、起始时间边界、默认 20 条及游标跨页、空签到时间、会籍期计算、401、普通会员和访客响应。数据库迁移独立检查四张表、历史索引、从空库升降再升和 Alembic 结构漂移。两轮原始运行记录见同目录的两个 `*-check.txt`。
