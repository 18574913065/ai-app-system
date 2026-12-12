# AGENTS.md

> 本文件是本仓库的协作规范，面向所有 AI 代理与开发者。
> 核心原则：**优先复用现有框架与组件；无法满足时，先说明方案并征得确认，再引入新依赖或自研组件。**

## 1. 技术栈

前端（根目录）：

- Vue 3 + TypeScript，统一使用 `<script setup lang="ts">` 与 Composition API
- Vite 7、Element Plus 2.11、TailwindCSS 4、SCSS
- Pinia、Vue Router、@pureadmin/table、@pureadmin/descriptions、@pureadmin/utils
- 模板基于 pure-admin-thin，布局与主题机制保持原样

后端（`server/`）：

- Python 3.12、FastAPI、SQLAlchemy 2.0 async、Alembic、Pydantic v2
- PostgreSQL + pgvector（生产）；SQLite 仅限本机 P0/P1 验证

包管理：pnpm。禁止用 npm / yarn 安装依赖，不要提交 `package-lock.json`。

## 2. 复用优先（硬性规则）

改动前按以下顺序查找现有方案：

1. 项目封装组件：`src/components/Re*`（ReDialog、ReSegmented、RePureTableBar、ReIcon、RePerms、ReText、ReCol、ReAuth）
2. Element Plus 组件（已在 `src/plugins/elementPlus.ts` 全局注册）
3. 现有 hooks 与工具：`src/utils`、`src/layout/hooks`、`@pureadmin/utils`
4. Tailwind 工具类与 `src/style` 中的全局样式
5. 以上都不满足，才考虑新组件

常用能力索引：

| 能力                     | 现有实现                                |
| ------------------------ | --------------------------------------- |
| HTTP / 拦截器 / 刷新令牌 | `src/utils/http`                        |
| SSE 流式                 | `src/utils/sse.ts`                      |
| 表格                     | `@pureadmin/table` + `RePureTableBar`   |
| 弹窗                     | `ReDialog`                              |
| 分段控件                 | `ReSegmented` / `ElSegmented`           |
| 图标                     | `ReIcon` + iconify（`~icons/...`）      |
| 权限                     | `v-perms`、`RePerms`、路由 `roles`      |
| 主题切换                 | `useDataThemeChange` + Element CSS 变量 |
| 演示账号                 | `src/utils/demoAccounts.ts`             |

### 组件优先（硬性规则）

- 优先使用组件库已有组件及其默认能力：能用组件 prop、slot、事件解决的，不新增自定义组件，也不覆盖默认样式。
- 不手写或重绘已有组件：空状态用 `el-empty`，表格用 `el-table`，分页用 `el-pagination`，上传用 `el-upload`，弹窗用 `ReDialog` / `el-dialog`，标签用 `el-tag`。
- 自定义 CSS 只用于布局与必要的品牌化；不为单个页面重写组件默认视觉，不复制组件库已有样式。
- 表格列默认不设置 `width` / `min-width`，交给 `el-table` 自动分配；确需固定宽度时先说明并征得确认。
- 需要偏离组件默认外观时，先说明原因与影响范围，确认后再改。

### 新增依赖或自研前必须确认

出现以下任一情况，先暂停实现，向用户说明「现有方案哪里不满足、候选方案、影响面」，确认后再动手：

- 新增第三方依赖（UI 库、图标库、工具库、字体等）
- 自研通用组件或替换现有封装
- 修改全局主题、布局、路由、构建配置
- 改动后端技术栈或数据模型
- 大范围重构、目录调整

禁止引入重复能力的 UI 库：Ant Design Vue、Naive UI、Vuetify、Arco Design 等。

## 3. UI 与布局规范

- 颜色、圆角、间距、字号优先使用 Element CSS 变量：`--el-color-*`、`--el-text-color-*`、`--el-border-color-*`、`--el-border-radius-*`、`--el-fill-color-*`；不硬编码 hex。
- 间距使用 4 / 8 / 12 / 16 / 24 的节奏，避免 6、18 等无规律值。
- 表单：同一表单内控件同宽、同圆角；单列宽度沿用页面既有值（登录页 360px）。
- 层级：一屏一个主操作；辅助入口降级为文字链接、次级按钮，或放在主按钮下方并用分隔线隔开。不要让辅助控件与主按钮同等醒目。
- 响应式：至少覆盖移动端单列；关键页面在 1280 / 968 / 640 宽度下检查。
- 可访问性：
  - 可点击元素具备 hover、focus-visible、disabled 状态
  - 使用语义化 `button` / `a`，不要用 `div` 冒充按钮
  - 尊重 `prefers-reduced-motion`
- 暗色模式：使用 CSS 变量，不写死白色/黑色背景与文字色。
- 图标优先 iconify 与 `ReIcon`，不新增图标库，不内联大段 SVG。
- 文案：中文、动词开头、动作与结果一致（按钮「登录」→ 提示「登录成功」）；不加装饰性标签。

## 4. 文件与代码约定

- 页面：`src/views/<模块>/<页面>/index.vue`
- 通用组件：`src/components/<Name>/`，通过 `index.ts` 导出
- 接口：`src/api/*.ts`；类型与接口同文件或放在 `types/`
- 状态：`src/store/modules/*.ts`
- 路由与权限：`src/router`，沿用 `roles` 与 `v-perms`，不绕过
- 不在组件中直接写裸 `fetch` / `axios`；统一走 `src/utils/http`
- 不复制第三方 demo 的样式与组件；带进来的代码必须改成项目既有风格

## 5. 验证流程

每次改动完成后至少执行：

```bash
pnpm typecheck
pnpm exec eslint <改动文件> --max-warnings 0
```

涉及样式时再执行：

```bash
pnpm lint:stylelint
```

页面类改动需实际打开页面验证；UI 调整建议截图自查。后端改动执行：

```bash
cd server
.venv/Scripts/python.exe -m pytest -q
```

## 6. 明确禁止

- 引入重复的 UI 组件库、图标库、字体
- 手写已有封装的替代品（弹窗、表格、分页、权限按钮等）
- 重写或重绘组件库已有组件（空状态、表格、分页、上传等），或用自定义 CSS 复刻其默认样式
- 硬编码主题色或魔法间距
- 为单个页面修改全局样式或 Element Plus 变量
- 未经确认新增运行时依赖或重构目录
- 擅自 `git commit` / `git push`，或改动无关文件
