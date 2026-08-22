#!/usr/bin/env node
/**
 * ds-text2video-3 WebUI —— 文言文历史故事短视频流水线面板
 *
 * 功能：
 *   - 任务列表（stories.json + tasks.json + work/<id>/variant.json 变体信息）
 *   - 一键启动流水线（run_all.py / 单个故事）并实时查看日志
 *   - 在线播放成片 MP4，浏览每集的中间产物（脚本 / 字幕 / 场景图 / 人声）
 *
 * 环境变量：
 *   TEXT2VIDEO_DIR      项目根目录（默认：本文件上一级）
 *   TEXT2VIDEO_PYTHON   Python 解释器（默认自动探测）
 *   HOST / PORT         绑定地址（默认 127.0.0.1:3005）
 */
import { spawn, spawnSync } from "node:child_process";
import { createServer } from "node:http";
import { createReadStream } from "node:fs";
import { appendFile, mkdir, readFile, readdir, stat } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PROJECT = resolve(process.env.TEXT2VIDEO_DIR || join(HERE, ".."));
const HOST = process.env.HOST || "127.0.0.1";
const PORT = Number(process.env.PORT || 3005);
const LOG_DIR = join(HERE, "logs");
const RUN_LOG = join(LOG_DIR, "run.log");

await mkdir(LOG_DIR, { recursive: true });

/* ------------------------------------------------------------------ */
/* Python 解释器探测                                                    */
/* ------------------------------------------------------------------ */

function pickPython() {
  const candidates = [
    process.env.TEXT2VIDEO_PYTHON,
    "/Users/william.jiang/miniconda3/bin/python",
    "/opt/homebrew/bin/python3",
    "/usr/bin/python3",
    "python3",
  ].filter(Boolean);

  for (const candidate of candidates) {
    try {
      const r = spawnSync(
        candidate,
        ["-c", "import openai, edge_tts, requests; print('ok')"],
        { encoding: "utf8", timeout: 15000 },
      );
      if (r.status === 0) return candidate;
    } catch {
      /* try next */
    }
  }
  return candidates[0];
}

const PYTHON = pickPython();

/* ------------------------------------------------------------------ */
/* 变体名称映射（启动时从 pipeline/variants.py 提取一次并缓存）          */
/* ------------------------------------------------------------------ */

let VARIANT_NAMES = { art: {}, voice: {}, narration: {}, ratio: {} };
try {
  const code = [
    "import json, sys",
    'sys.path.insert(0, "pipeline")',
    "from variants import ART_STYLES, VOICES, NARRATIONS, RATIOS",
    "print(json.dumps({",
    "  'art': {k: v['name'] for k, v in ART_STYLES.items()},",
    "  'voice': {k: v['name'] for k, v in VOICES.items()},",
    "  'narration': {k: v.split('风格')[0] for k, v in NARRATIONS.items()},",
    "  'ratio': {k: {'weight': v['weight'], 'out_w': v['out_w'], 'out_h': v['out_h']} for k, v in RATIOS.items()},",
    "}, ensure_ascii=False))",
  ].join("\n");
  const r = spawnSync(PYTHON, ["-c", code], {
    cwd: PROJECT,
    encoding: "utf8",
    timeout: 15000,
  });
  if (r.status === 0) VARIANT_NAMES = JSON.parse(r.stdout.trim());
} catch {
  /* 保持空映射 */
}

/* ------------------------------------------------------------------ */
/* 运行日志                                                            */
/* ------------------------------------------------------------------ */

let runLogBuffer = "";

function appendRunLog(text) {
  const line = `[${new Date().toISOString()}] ${text}\n`;
  runLogBuffer += line;
  if (runLogBuffer.length > 256 * 1024) {
    runLogBuffer = runLogBuffer.slice(runLogBuffer.length - 256 * 1024);
  }
  appendFile(RUN_LOG, line).catch(() => {});
}

function tailLines(text, n) {
  return text
    .split("\n")
    .map((l) => l.trimEnd())
    .filter((l) => l.length > 0)
    .slice(-n);
}

/* ------------------------------------------------------------------ */
/* 项目状态                                                            */
/* ------------------------------------------------------------------ */

async function readJson(rel) {
  try {
    return JSON.parse(await readFile(join(PROJECT, rel), "utf8"));
  } catch {
    return {};
  }
}

async function listOutputs() {
  try {
    const files = await readdir(join(PROJECT, "output"));
    const outputs = [];
    for (const file of files) {
      if (!file.toLowerCase().endsWith(".mp4")) continue;
      try {
        const s = await stat(join(PROJECT, "output", file));
        outputs.push({
          file,
          url: `/output/${encodeURIComponent(file)}`,
          sizeBytes: s.size,
          mtime: s.mtime.toISOString(),
        });
      } catch {
        /* skip */
      }
    }
    return outputs.sort((a, b) => (a.file < b.file ? -1 : 1));
  } catch {
    return [];
  }
}

async function listWorkFiles(storyId) {
  const base = join(PROJECT, "work", storyId);
  const files = [];
  try {
    const names = await readdir(base);
    for (const n of names) {
      const p = join(base, n);
      const s = await stat(p);
      if (s.isFile()) {
        files.push({
          name: n,
          url: `/work/${storyId}/${encodeURIComponent(n)}`,
          sizeBytes: s.size,
          mtime: s.mtime.toISOString(),
          ext: extname(n).toLowerCase(),
        });
      }
    }
  } catch {
    /* 尚无中间产物 */
  }
  try {
    const names = (await readdir(join(base, "scenes"))).sort();
    for (const n of names) {
      if (!n.toLowerCase().endsWith(".png")) continue;
      const p = join(base, "scenes", n);
      const s = await stat(p);
      files.push({
        name: `scenes/${n}`,
        url: `/work/${storyId}/scenes/${encodeURIComponent(n)}`,
        sizeBytes: s.size,
        mtime: s.mtime.toISOString(),
        ext: ".png",
      });
    }
  } catch {
    /* 无场景图 */
  }
  return files.sort((a, b) => a.name.localeCompare(b.name));
}

function describeVariant(v) {
  if (!v || typeof v !== "object") return "";
  const art = VARIANT_NAMES.art[v.art_style] || v.art_style || "";
  const voice = VARIANT_NAMES.voice[v.voice] || v.voice || "";
  const narr = VARIANT_NAMES.narration[v.narration] || v.narration || "";
  const parts = [art, voice, narr, v.ratio].filter(Boolean);
  if (v.bgm) parts.push(`BGM: ${v.bgm}`);
  return parts.join(" · ");
}

async function buildStatus() {
  const [stories, tasks, outputs] = await Promise.all([
    readJson("stories.json"),
    readJson("tasks.json"),
    listOutputs(),
  ]);
  const list = Array.isArray(stories)
    ? await Promise.all(
        stories.map(async (s) => {
          const variant = await readJson(`work/${s.id}/variant.json`);
          return {
            id: s.id,
            title: s.title,
            source: s.source,
            wordCount: s.word_count,
            originalText: s.original_text || "",
            status: tasks[s.id]?.status ?? "pending",
            updatedAt: tasks[s.id]?.updated_at ?? null,
            error: tasks[s.id]?.error ?? "",
            variant: variant && typeof variant === "object" && variant.story_id ? variant : null,
            variantText: describeVariant(variant),
            variantLabels:
              variant && typeof variant === "object"
                ? {
                    art: VARIANT_NAMES.art[variant.art_style] || variant.art_style || "",
                    voice: VARIANT_NAMES.voice[variant.voice] || variant.voice || "",
                    narration: VARIANT_NAMES.narration[variant.narration] || variant.narration || "",
                  }
                : null,
            output: outputs.find((o) => o.file.startsWith(`${s.id}_`)) ?? null,
            workFiles: await listWorkFiles(s.id),
          };
        }),
      )
    : [];

  return {
    project: PROJECT,
    python: PYTHON,
    port: PORT,
    stories: list,
    outputs,
    running: running
      ? {
          pid: running.pid,
          startedAt: running.startedAt,
          uptimeMs: Date.now() - running.startedAt,
          ids: running.ids,
        }
      : null,
  };
}

/* ------------------------------------------------------------------ */
/* 流水线启停                                                          */
/* ------------------------------------------------------------------ */

let running = null;

function killRun(signal) {
  if (!running) return;
  try {
    process.kill(-running.pid, signal);
  } catch {
    try {
      process.kill(running.pid, signal);
    } catch {
      /* already gone */
    }
  }
}

function startRun(ids) {
  if (running) return { error: "已有任务在运行，请先停止" };

  const args = ["pipeline/run_all.py", ...ids];
  appendRunLog(`--- run started (python=${PYTHON}, ids=${ids.length ? ids.join(",") : "剩余全部"}) ---`);

  const child = spawn(PYTHON, args, {
    cwd: PROJECT,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
  });

  running = { proc: child, pid: child.pid, startedAt: Date.now(), ids };

  const onData = (d) => appendRunLog(d.toString().replace(/\n$/, ""));
  child.stdout.on("data", onData);
  child.stderr.on("data", onData);

  child.on("error", (err) => {
    appendRunLog(`[wrapper] spawn error: ${err.message}`);
    running = null;
  });

  child.on("exit", (code, signal) => {
    appendRunLog(`--- run finished (code=${code}, signal=${signal}) ---`);
    running = null;
  });

  return { started: true, pid: child.pid, ids };
}

function stopRun() {
  if (!running) return { error: "当前没有运行中的任务" };
  appendRunLog("[wrapper] stop requested");
  killRun("SIGTERM");
  const killer = setTimeout(() => {
    if (running) {
      appendRunLog("[wrapper] SIGTERM ignored, sending SIGKILL");
      killRun("SIGKILL");
    }
  }, 5000);
  killer.unref?.();
  return { stopped: true };
}

/* ------------------------------------------------------------------ */
/* HTTP 服务                                                           */
/* ------------------------------------------------------------------ */

function sendJson(res, status, obj) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(JSON.stringify(obj, null, 2));
}

function readBody(req) {
  return new Promise((resolveBody) => {
    let data = "";
    req.on("data", (c) => {
      data += c;
      if (data.length > 64 * 1024) req.destroy();
    });
    req.on("end", () => {
      try {
        resolveBody(data ? JSON.parse(data) : {});
      } catch {
        resolveBody({});
      }
    });
    req.on("error", () => resolveBody({}));
  });
}

function serveFile(res, filePath, rangeHeader) {
  stat(filePath)
    .then((info) => {
      if (!info.isFile()) throw new Error("not a file");
      const size = info.size;
      const mime =
        {
          ".html": "text/html; charset=utf-8",
          ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8",
          ".json": "application/json; charset=utf-8",
          ".mp4": "video/mp4",
          ".webm": "video/webm",
          ".png": "image/png",
          ".jpg": "image/jpeg",
          ".jpeg": "image/jpeg",
          ".gif": "image/gif",
          ".wav": "audio/wav",
          ".mp3": "audio/mpeg",
          ".m4a": "audio/mp4",
          ".srt": "text/plain; charset=utf-8",
          ".txt": "text/plain; charset=utf-8",
        }[extname(filePath).toLowerCase()] || "application/octet-stream";

      if (rangeHeader) {
        const m = /bytes=(\d*)-(\d*)/.exec(rangeHeader);
        let start = m && m[1] ? parseInt(m[1], 10) : 0;
        let end = m && m[2] ? parseInt(m[2], 10) : size - 1;
        if (Number.isNaN(start) || start < 0) start = 0;
        if (Number.isNaN(end) || end >= size) end = size - 1;
        if (start > end) {
          res.writeHead(416, { "Content-Range": `bytes */${size}` });
          return res.end();
        }
        res.writeHead(206, {
          "Content-Type": mime,
          "Content-Length": end - start + 1,
          "Content-Range": `bytes ${start}-${end}/${size}`,
          "Accept-Ranges": "bytes",
          "Cache-Control": "no-cache",
        });
        return createReadStream(filePath, { start, end }).pipe(res);
      }
      res.writeHead(200, {
        "Content-Type": mime,
        "Content-Length": size,
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-cache",
      });
      createReadStream(filePath).pipe(res);
    })
    .catch(() => {
      res.writeHead(404);
      res.end("Not found");
    });
}

const ID_RE = /^[A-Za-z0-9_-]+$/;

const server = createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  const { pathname } = url;

  if (req.method === "GET" && pathname === "/healthz") {
    return sendJson(res, 200, { ok: true });
  }

  if (req.method === "GET" && pathname === "/api/status") {
    return sendJson(res, 200, await buildStatus());
  }

  if (req.method === "GET" && pathname === "/api/logs") {
    const lines = Math.min(Number(url.searchParams.get("lines") ?? 200), 2000);
    return sendJson(res, 200, { logs: tailLines(runLogBuffer, lines) });
  }

  if (req.method === "POST" && pathname === "/api/run") {
    const body = await readBody(req);
    const ids = Array.isArray(body.ids)
      ? body.ids.filter((x) => typeof x === "string")
      : [];
    const result = startRun(ids);
    return sendJson(res, result.error ? 409 : 202, result);
  }

  if (req.method === "POST" && pathname === "/api/stop") {
    return sendJson(res, 202, stopRun());
  }

  if (req.method === "GET" && pathname.startsWith("/output/")) {
    const file = decodeURIComponent(pathname.slice("/output/".length));
    if (file.includes("/") || file.includes("\\") || file.includes("..")) {
      res.writeHead(400);
      return res.end("bad request");
    }
    return serveFile(res, join(PROJECT, "output", file), req.headers.range);
  }

  if (req.method === "GET" && pathname.startsWith("/work/")) {
    const parts = pathname.split("/").filter(Boolean); // ["work", id, ...sub]
    const id = parts[1];
    const sub = parts.slice(2).join("/");
    if (!id || !ID_RE.test(id) || !sub || sub.includes("..")) {
      res.writeHead(400);
      return res.end("bad request");
    }
    return serveFile(res, join(PROJECT, "work", id, ...parts.slice(2)), req.headers.range);
  }

  if (req.method === "GET" && pathname === "/") {
    return serveFile(res, join(HERE, "index.html"), req.headers.range);
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ error: "not found" }));
});

server.listen(PORT, HOST, () => {
  console.log(`[webui] 面板地址 http://${HOST}:${PORT}`);
  console.log(`[webui] 项目目录 ${PROJECT}，Python ${PYTHON}`);
});

process.on("SIGINT", () => {
  killRun("SIGTERM");
  setTimeout(() => process.exit(0), 300).unref();
});
process.on("SIGTERM", () => {
  killRun("SIGTERM");
  setTimeout(() => process.exit(0), 300).unref();
});
process.on("exit", () => {
  if (running) {
    try {
      process.kill(-running.pid, "SIGKILL");
    } catch {
      /* best effort */
    }
  }
});
