# CLAUDE.md

本项目的协作规范统一维护在 @AGENTS.md，所有改动必须遵守：

- 优先复用现有框架、Element Plus 与 `src/components/Re*` 封装
- 组件优先使用组件库默认实现与样式（如 `el-empty`、`el-table`、`el-pagination`），不重写、不造轮子
- 表格列默认不设置 `width` / `min-width`，等明确要求后再加
- 新增依赖、自研组件、改全局主题 / 路由 / 构建配置前，先说明原因并征得确认
- 每次改动后执行 `pnpm typecheck` 与 ESLint
