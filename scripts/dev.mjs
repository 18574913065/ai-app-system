import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const isWin = process.platform === "win32";
const python = join(
  root,
  "server",
  ".venv",
  isWin ? "Scripts/python.exe" : "bin/python"
);

if (!existsSync(python)) {
  console.error(`未找到 Python 虚拟环境：${python}`);
  process.exit(1);
}

const services = [
  {
    name: "api",
    color: "\x1b[36m",
    command: python,
    args: ["-m", "uvicorn", "app.main:app", "--port", "8000"],
    cwd: join(root, "server")
  },
  {
    name: "web",
    color: "\x1b[35m",
    command: isWin ? (process.env.ComSpec ?? "cmd.exe") : "pnpm",
    args: isWin ? ["/d", "/s", "/c", "pnpm dev"] : ["dev"],
    cwd: root
  }
];

let exiting = false;

function stopAll(code) {
  if (exiting) return;
  exiting = true;
  for (const child of children) {
    if (child.exitCode !== null) continue;
    if (isWin)
      spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], {
        stdio: "ignore"
      });
    else child.kill("SIGTERM");
  }
  process.exit(code);
}

function pipe(stream, name, color) {
  let buffer = "";
  stream.setEncoding("utf8").on("data", chunk => {
    buffer += chunk;
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop();
    for (const line of lines) {
      if (line) process.stdout.write(`${color}[${name}]\x1b[0m ${line}\n`);
    }
  });
}

const children = services.map(service => {
  const child = spawn(service.command, service.args, {
    cwd: service.cwd,
    stdio: ["ignore", "pipe", "pipe"]
  });
  pipe(child.stdout, service.name, service.color);
  pipe(child.stderr, service.name, service.color);
  child.on("error", err => {
    console.error(`[${service.name}] 启动失败：${err.message}`);
    stopAll(1);
  });
  child.on("exit", code => {
    if (exiting) return;
    console.error(
      `[${service.name}] 已退出（code=${code ?? "signal"}），停止全部服务`
    );
    stopAll(code ?? 1);
  });
  return child;
});

process.on("SIGINT", () => stopAll(0));
process.on("SIGTERM", () => stopAll(0));
