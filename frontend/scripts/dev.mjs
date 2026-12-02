import { existsSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const frontend = fileURLToPath(new URL("..", import.meta.url));
const root = path.dirname(frontend);
const virtualPython = path.join(
  root,
  ".venv",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const python = existsSync(virtualPython)
  ? virtualPython
  : process.platform === "win32"
    ? "python"
    : "python3";
const backend = spawn(
  python,
  ["-m", "flask", "--app", "wsgi", "run", "--port", "5000"],
  {
    cwd: path.join(root, "backend"),
    stdio: "inherit",
    env: {
      ...process.env,
      SECRET_KEY: process.env.SECRET_KEY || randomBytes(32).toString("hex"),
    },
  },
);
let vite;
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  backend.kill();
  vite?.kill();
  process.exitCode = code;
}
backend.on("error", (error) => {
  console.error(error.message);
  stop(1);
});
backend.on("exit", (code) => stop(code || 0));
process.on("SIGINT", () => stop());
process.on("SIGTERM", () => stop());

try {
  let ready = false;
  for (let attempt = 0; attempt < 50 && !stopping; attempt++) {
    try {
      const response = await fetch("http://127.0.0.1:5000/api/health");
      if (response.ok) {
        ready = true;
        break;
      }
    } catch {
      /* Wait for the development API to start. */
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  if (!ready)
    throw new Error(
      "Flask did not become ready. Install the backend dependencies and run database migrations first.",
    );
  vite = spawn(
    process.execPath,
    [
      path.join(frontend, "node_modules/vite/bin/vite.js"),
      "--host",
      "0.0.0.0",
      ...process.argv.slice(2),
    ],
    { cwd: frontend, stdio: "inherit" },
  );
  vite.on("error", (error) => {
    console.error(error.message);
    stop(1);
  });
  vite.on("exit", (code) => stop(code || 0));
} catch (error) {
  console.error(error.message);
  stop(1);
}
