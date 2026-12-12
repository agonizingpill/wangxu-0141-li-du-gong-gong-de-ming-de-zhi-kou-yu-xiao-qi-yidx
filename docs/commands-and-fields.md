# 请求字段和参照关系

- `district` 读取 ward, postcode, boundaries，关联 无外部记录。示例请求 `{"ref": "d-north", "ward": "北埠", "postcode": "310201", "boundaries": "北至埠桥，南至虹路"}`。
- `road-range` 读取 official, first_no, last_no, parity，关联 districts。示例请求 `{"ref": "road-carp", "official": "鲤鱼巷", "first_no": 2, "last_no": 62, "parity": "even", "districts": "d-north"}`。
- `spoken-alias` 读取 spoken, locale, reviewed, evidence，关联 roads。示例请求 `{"ref": "a-carp", "spoken": "鱼仔巷", "locale": "local", "reviewed": true, "evidence": "北埠老门牌照片第8页", "roads": "road-carp"}`。
- `address-edition` 读取 edition, effective, approver，关联 aliases。示例请求 `{"ref": "release-north", "edition": 7, "effective": "2026-12-10", "approver": "公共地名审订席", "aliases": "a-carp"}`。
- `address-slip` 读取 house_no, incoming, purpose，关联 editions, roads。示例请求 `{"ref": "slip-32", "house_no": 32, "incoming": "鱼仔巷三十二号", "purpose": "问路", "editions": "release-north", "roads": "road-carp"}`。
- `repair-notice` 读取 period, issued_on, grouping, slips，关联 readbacks。示例请求 `{"ref": "notice-1", "period": 1, "issued_on": "2026-12-12", "grouping": "street", "slips": ["repair-carp-2", "repair-carp-4", "repair-carp-6", "repair-willow-2", "repair-willow-4", "repair-willow-6"]}`。

`repair-notice` 的 `grouping` 取 `street`（按街巷，给街坊约人带路）或 `work`（按工种，给维修队排班），每期只登一种，缺省为 `street`。`slips` 至少一个，须为有效报修单；同一户多张单只算一次。
