# 业务操作路径

北埠公共事务窗口把热线中的口语街巷和手写门牌翻成统一地址，用于执勤人员给出到达说明。窗口审订员负责复核同名和失效词条。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `district` | `{"display": "北埠 · 310201", "hamlet_ok": 1}` |
| districts | `road-range` | `{"numbering": "2–62 偶数", "door_count": 31}` |
| roads | `spoken-alias` | `{"key": "鱼仔巷", "review_state": "approved"}` |
| aliases | `address-edition` | `{"effective_on": "2026-12-10", "approved_terms": 1}` |
| editions、roads | `address-slip` | `{"delivery_form": "北埠 鲤鱼巷32号", "usage": "public"}` |
| readbacks | `repair-notice` | `{"grouping": "street", "households": 6, "groups": [{"group": "北埠鲤鱼巷", "households": 3}, {"group": "西埠柳堤街", "households": 3}]}` |

## 报修公示

报修与问路共用 `address-slip`：`purpose` 不是 `问路` 的单据记为 `needs_review`，即报修户。普通问路单照常公开；报修单的来电原话与门牌只留在窗口，公众在留单列表与单号查询中都读不到。

窗口用 `repair-notice` 按期为有效报修户开一期公示。每期只登一套分组，动手前先替窗口选定：

- `street` 按街巷分组，回答“各街报了几户”，供街坊约人带路；
- `work` 按工种分组，回答“修路、修灯各有几户”，供维修队排班。

公示结果只登户数，不登门牌与原话。所有有效报修户每户算一次；组内不足三户的组不登；只剩一组就只报全区户数；全区不足三户则不报。组名给出街巷（含 ward）或工种（`修路`、`修灯`）。

公示在发出时冻结成员单号与分组，之后公众查询按现时有效单重算：源记录撤回会让公众只剩仍有效的户，窗口人员凭期号仍可核对发出时的原单和当时分组。

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。
