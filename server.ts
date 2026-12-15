/**
 * Axitex Project Hub — Pure Reverse Proxy Entrypoint (Port 3000 -> Python 5055)
 *
 * Single runtime architecture:
 *   All API routes, SSR HTML, auth/RBAC, AI estimation, notifications,
 *   audit logging, and SQLite persistence live exclusively in the Python 3
 *   engine (`app.py`, listening on internal port 5055).
 *
 * This Node process exists solely to spawn `app.py` (unless an external
 * instance is already listening on PYTHON_INTERNAL_PORT) and forward HTTP
 * requests from `PORT` (default 3000) to `127.0.0.1:5055`.
 */

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { spawn, spawnSync, type ChildProcess } from "node:child_process";

const ROOT_DIR = process.cwd();
const PUBLIC_PORT = Number(process.env.PORT || 3000);
const PUBLIC_HOST = process.env.HOST || "0.0.0.0";
const PYTHON_INTERNAL_PORT = Number(process.env.PYTHON_INTERNAL_PORT || 5055);
const PYTHON_INTERNAL_HOST = "127.0.0.1";

function loadDotEnv(envPath: string): void {
  if (!fs.existsSync(envPath)) return;
  try {
    const raw = fs.readFileSync(envPath, "utf-8");
    for (const line of raw.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) continue;
      const eq = trimmed.indexOf("=");
      if (eq <= 0) continue;
      const key = trimmed.slice(0, eq).trim();
      let val = trimmed.slice(eq + 1).trim();
      if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
        val = val.slice(1, -1);
      }
      if (!(key in process.env)) {
        process.env[key] = val;
      }
    }
  } catch {
    // Non-fatal if .env is unreadable
  }
}

loadDotEnv(path.join(ROOT_DIR, ".env"));

let pythonChild: ChildProcess | null = null;
let pythonReady = false;
let lastStartupError = "";

function resolvePythonBin(): string | null {
  const candidates = [
    process.env.PYTHON_BIN,
    process.platform === "win32" ? path.join(ROOT_DIR, ".venv", "Scripts", "python.exe") : path.join(ROOT_DIR, ".venv", "bin", "python"),
    "python",
    "python3",
  ].filter((c): c is string => Boolean(c));

  for (const cmd of candidates) {
    try {
      const check = spawnSync(cmd, ["-c", "import sys, sqlite3; assert sys.version_info[0] == 3; print(sys.executable)"], {
        encoding: "utf-8",
        timeout: 3000,
      });
      if (check.status === 0 && (check.stdout || "").trim()) {
        return cmd;
      }
    } catch {
      // Try next candidate
    }
  }
  return null;
}

function probePythonHealth(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      { host: PYTHON_INTERNAL_HOST, port: PYTHON_INTERNAL_PORT, path: "/api/health", timeout: 800 },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      }
    );
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForPythonReady(maxWaitMs = 5000): Promise<boolean> {
  if (pythonReady) return true;
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline) {
    if (await probePythonHealth()) {
      pythonReady = true;
      return true;
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  return false;
}

async function startPythonEngine(): Promise<void> {
  if (await probePythonHealth()) {
    pythonReady = true;
    console.log(`[Axitex Proxy] Attached to running Python engine at http://${PYTHON_INTERNAL_HOST}:${PYTHON_INTERNAL_PORT}`);
    return;
  }

  const pyBin = resolvePythonBin();
  if (!pyBin) {
    lastStartupError = "Python 3 runtime not found. Install Python 3.11+ or set PYTHON_BIN.";
    console.error(`[Axitex Proxy] ${lastStartupError}`);
    return;
  }

  const appPy = path.join(ROOT_DIR, "app.py");
  if (!fs.existsSync(appPy)) {
    lastStartupError = `Missing Python entrypoint at ${appPy}`;
    console.error(`[Axitex Proxy] ${lastStartupError}`);
    return;
  }

  pythonChild = spawn(
    pyBin,
    [appPy, "--host", PYTHON_INTERNAL_HOST, "--port", String(PYTHON_INTERNAL_PORT)],
    {
      cwd: ROOT_DIR,
      env: { ...process.env, PORT: String(PYTHON_INTERNAL_PORT), HOST: PYTHON_INTERNAL_HOST },
      stdio: ["ignore", "pipe", "pipe"],
    }
  );

  pythonChild.stdout?.on("data", (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) console.log(text);
  });

  pythonChild.stderr?.on("data", (chunk: Buffer) => {
    const text = chunk.toString().trim();
    if (text) {
      lastStartupError = text;
      console.error("[Python]", text);
    }
  });

  pythonChild.on("exit", (code) => {
    pythonReady = false;
    pythonChild = null;
    if (code !== 0 && code !== null) {
      lastStartupError = `Python process exited with code ${code}`;
      console.error(`[Axitex Proxy] ${lastStartupError}`);
    }
  });

  if (await waitForPythonReady(8000)) {
    console.log(`[Axitex Proxy] Python engine ready on http://${PYTHON_INTERNAL_HOST}:${PYTHON_INTERNAL_PORT}`);
  } else {
    console.warn(`[Axitex Proxy] Python engine did not pass /api/health within 8s; continuing to proxy on demand.`);
  }
}

async function proxyRequest(req: http.IncomingMessage, res: http.ServerResponse): Promise<void> {
  if (!pythonReady) {
    const ready = await waitForPythonReady(3000);
    if (!ready) {
      res.writeHead(503, { "Content-Type": "application/json; charset=utf-8" });
      res.end(
        JSON.stringify({
          error: "Python backend unavailable",
          detail: lastStartupError || `Could not reach http://${PYTHON_INTERNAL_HOST}:${PYTHON_INTERNAL_PORT}`,
        })
      );
      return;
    }
  }

  const proxyReq = http.request(
    {
      host: PYTHON_INTERNAL_HOST,
      port: PYTHON_INTERNAL_PORT,
      path: req.url || "/",
      method: req.method || "GET",
      headers: {
        ...req.headers,
        host: `${PYTHON_INTERNAL_HOST}:${PYTHON_INTERNAL_PORT}`,
        "x-forwarded-host": String(req.headers.host || ""),
        "x-forwarded-proto": "http",
      },
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res);
    }
  );

  proxyReq.on("error", (err) => {
    pythonReady = false;
    if (!res.headersSent) {
      res.writeHead(502, { "Content-Type": "application/json; charset=utf-8" });
    }
    res.end(JSON.stringify({ error: "Bad gateway proxying to Python backend", detail: String(err.message || err) }));
  });

  req.pipe(proxyReq);
}

const server = http.createServer((req, res) => {
  void proxyRequest(req, res);
});

function shutdown(): void {
  if (pythonChild) {
    try {
      pythonChild.kill("SIGTERM");
    } catch {
      // ignore
    }
  }
  server.close(() => process.exit(0));
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

void startPythonEngine().then(() => {
  server.listen(PUBLIC_PORT, PUBLIC_HOST, () => {
    console.log(
      `[Axitex Proxy] Listening on http://${PUBLIC_HOST}:${PUBLIC_PORT} -> http://${PYTHON_INTERNAL_HOST}:${PYTHON_INTERNAL_PORT}`
    );
  });
});
