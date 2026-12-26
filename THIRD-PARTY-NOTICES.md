# 第三方组件与许可声明

本项目采用 Apache License 2.0 开源，同时包含或依赖以下第三方组件。各组件的版权与许可归其原作者所有，使用与分发时请遵守对应协议。

## 1. pure-admin-thin

本项目前端基于 [pure-admin-thin](https://github.com/pure-admin/pure-admin-thin) 二次开发，原项目采用 MIT License，版权与许可声明如下：

```text
MIT License

Copyright (c) 2020-present, pure-admin

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. 主要前端依赖

| 组件 | 许可 |
| --- | --- |
| Vue、Vue Router、Pinia | MIT |
| Element Plus | MIT |
| Vite、TailwindCSS | MIT |
| Axios、markdown-it、Shiki、dayjs | MIT |
| DOMPurify | Apache-2.0 OR MPL-2.0 |
| ECharts | Apache-2.0 |
| `@pureadmin/table`、`@pureadmin/descriptions`、`@pureadmin/utils` | MIT |

## 3. 主要后端依赖

| 组件 | 许可 |
| --- | --- |
| FastAPI、Uvicorn | MIT / BSD-3-Clause |
| SQLAlchemy、Alembic | MIT |
| Pydantic、pydantic-settings | MIT |
| asyncpg、aiosqlite | Apache-2.0 / MIT |
| httpx | BSD-3-Clause |
| LangGraph、langchain-core、langchain-openai | MIT |
| llama-index-core | MIT |
| python-docx、pdfplumber、pdfminer.six、PyJWT、pwdlib、pgvector | MIT |
| pypdfium2 | BSD-3-Clause / Apache-2.0 |
| Pillow | MIT-CMU |
| tenacity | Apache-2.0 |

## 4. 说明

- 完整依赖清单与版本以 `pnpm-lock.yaml` 和 `server/pyproject.toml` 为准。
- 各依赖包的完整许可文本位于对应包目录或上游仓库中。
- 如对许可使用有疑问，请咨询专业法律意见。
