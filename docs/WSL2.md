# 为什么 Windows 上跑 Docker 需要 WSL2

> 日期：2026-12-12
> 适用：在 Windows 本机安装 Docker Desktop 并运行 PostgreSQL + pgvector 的开发环境。

## 一句话

Docker 容器本质上是 Linux 进程，而 Windows 内核不是 Linux 内核。WSL2 为 Windows 补上了这一层 Linux 内核，Docker Desktop 才能运行 Linux 容器。

## 核心原理

- 容器不是虚拟机，它直接复用宿主机的 Linux 内核特性：namespace（隔离）、cgroups（资源限制）、overlayfs（分层文件系统）。
- Windows 没有这些 Linux 内核能力，所以 Docker Desktop 必须在 Windows 上先跑一个轻量 Linux 环境，再把容器放进去。
- 在 Windows 上，这个 Linux 环境就是 WSL2：它提供一个由微软维护的真实 Linux 内核，运行在一个轻量虚拟机中。这也是安装 Docker Desktop 时要求开启「虚拟机平台」的原因。
- Docker Desktop 会自动创建自己的 WSL 发行版（`docker-desktop`），把 Docker Engine 跑在里面，不需要手动安装 Ubuntu。

结构：

```text
Windows 11
└─ Docker Desktop（Windows 应用）
   └─ WSL2（轻量 Linux 虚拟机，真实 Linux 内核）
      └─ Docker Engine（Linux 守护进程）
         └─ 容器：PostgreSQL 16 + pgvector
```

在 Linux 服务器上部署时不需要 WSL，因为宿主机本身就是 Linux；WSL 只是 Windows 用来补上「Linux 内核」这一层。旧方案中的 Hyper-V 后端也是同一思路，只是换成完整的 Hyper-V 虚拟机；WSL2 更轻、启动更快，所以是默认推荐。
