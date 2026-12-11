# FastAPI P1 联调说明

P0 完成了认证、令牌轮换、空动态路由和 SSE 回显；P1 在此基础上加入会话/消息持久化、DeepSeek 流式对话、停止与重新生成。知识库和 MES 工具从 P2/P3 开始。

对话需要配置 `DEEPSEEK_API_KEY`（见 `.env.example`）。未配置时流式接口会返回 `run.error`，事件码为 `LLM_NOT_CONFIGURED`，页面会显示对应错误。

## Windows 本机（无 Docker）

项目支持 Python 3.12+。本机 P0 默认使用 SQLite，避免为了认证测试强装 pgvector；从 P2 开始必须切换 PostgreSQL + pgvector，生产环境禁止 SQLite。

```bash
cd server
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
cp .env.example .env
# 修改 .env 中至少两个初始化密码；用户表为空时才会创建种子账号。
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

另开终端，在仓库根目录执行 `pnpm dev`，访问 `http://localhost:8848`。默认账号为 `admin` / `admin123456`、`common` / `common123456`，密码以 `.env` 为准。

页面位于 `AI 智能体 → AI 工作台`，可验证会话新建/重命名/删除、流式回答、停止生成、重新生成和历史消息持久化。FastAPI 文档位于 `http://127.0.0.1:8000/docs`。

会话 CRUD 与历史消息存放于 `conversations`、`messages`、`runs` 三张表；P1 新增迁移为 `alembic/versions/20261210_0002_create_chat_tables.py`。

## Docker Compose 联调

Docker Compose 使用 PostgreSQL 16 + pgvector，并通过 Alembic 建表：

```bash
cp server/.env.docker.example server/.env.docker
# 修改数据库密码、两个账号密码和 JWT_SECRET。
docker compose up --build
```

Web 默认只绑定 `http://127.0.0.1:8080`，API 8000 和 PostgreSQL 均不对宿主机开放。公开部署前：

1. 将 `server/.env.docker` 中 `APP_ENV` 改为 `production`，并替换所有示例密码和密钥；生产配置会拒绝 SQLite、默认密码和开发 JWT。
2. 将 `deploy/nginx/https.conf` 的 `ai.example.com` 替换为已备案域名。
3. 按该文件挂载证书，并将 web 的 80/443 对公网开放；不要公开 API 8000。
4. 保持单个 API worker。限流和运行取消状态仍是进程内实现，多 worker 会导致状态不共享；需要横向扩容时再改为 Redis 等共享存储。

## 验证

```bash
cd server
.venv/Scripts/python.exe -m pytest
.venv/Scripts/python.exe -m alembic upgrade head
```

Alembic 命令默认会升级 `.env` 配置的本地数据库。生产镜像启动时也会先执行 `alembic upgrade head`，再启动 Uvicorn。
