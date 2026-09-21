## 变更摘要

<!-- 说明改了什么，以及为什么需要修改。 -->

## 风险与数据口径

- [ ] 不改变研究口径；或已在下方说明公式、枚举、时间/方向语义变化
- [ ] 不包含 `.env`、私钥、Token、数据库备份或生产数据
- [ ] 数据库变更仅使用向前迁移，没有 destructive rollback
- [ ] 未把 fixture、推断值或未执行测试描述为生产 `PASS`

## 验证

- [ ] `ruff check .`
- [ ] `mypy packages/py/carryscope`
- [ ] `pytest`
- [ ] `npm run lint`
- [ ] `npm run typecheck`
- [ ] `npm run build`
- [ ] 已记录无法执行或仍为 `NOT_TESTED` 的项目

## 部署与回退

- 目标环境：
- 是否包含 migration：
- 是否需要暂停 timer：
- 应用回退 Commit SHA：
- 数据库向前修复方案：

## 截图或证据

<!-- UI 修改附截图；数据修改附可复现查询、fixture 或 evidence。 -->
