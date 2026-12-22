// Runs the built site and the Worker in Cloudflare's real local runtime and checks both.
// Needs `npm run build` first.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { request } from "node:http";
import { createServer } from "node:net";
import { setTimeout as sleep } from "node:timers/promises";

import { SECURITY_HEADERS } from "../edge/src/headers.ts";

const HOST = "127.0.0.1";
const TIMEOUT_MS = 60_000;
const ROOT = new URL("..", import.meta.url);

const CHECKS = [
  { path: "/", status: 200, type: "text/html", body: '<div id="root">' },
  { path: "/rings", status: 200, type: "text/html", body: '<div id="root">' },
  {
    path: "/api/v1/overview",
    status: 503,
    type: "application/problem+json",
    body: "The API is not connected yet",
  },
];

/** @returns {Promise<number>} */
async function freePort() {
  const server = createServer().listen(0, HOST);
  await once(server, "listening");
  const address = server.address();
  server.close();
  await once(server, "close");
  if (address === null || typeof address === "string") throw new Error("no free port");
  return address.port;
}

/**
 * node:http, because fetch refuses to send Sec-Fetch-Mode. Browsers send it on page loads.
 * @param {number} port
 * @param {string} path
 * @param {AbortSignal} signal
 * @returns {Promise<{ status: number | undefined, headers: import("node:http").IncomingHttpHeaders, body: string }>}
 */
function get(port, path, signal) {
  return new Promise((resolve, reject) => {
    const headers = { "Sec-Fetch-Mode": "navigate" };
    request({ host: HOST, port, path, headers, signal }, (response) => {
      let body = "";
      response.setEncoding("utf8");
      response.on("data", (chunk) => (body += chunk));
      response.on("end", () => {
        resolve({ status: response.statusCode, headers: response.headers, body });
      });
      response.on("error", reject);
    })
      .on("error", reject)
      .end();
  });
}

/**
 * @param {number} port
 * @param {AbortSignal} signal
 */
async function check(port, signal) {
  const failures = [];
  for (const { path, status, type, body } of CHECKS) {
    const response = await get(port, path, signal);
    const wrong = [];
    if (response.status !== status) wrong.push(`status ${response.status}, expected ${status}`);
    if (!response.headers["content-type"]?.startsWith(type)) {
      wrong.push(`content type ${response.headers["content-type"]}, expected ${type}`);
    }
    if (!response.body.includes(body)) wrong.push(`body does not contain ${body}`);
    for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
      if (response.headers[name.toLowerCase()] !== value) wrong.push(`wrong or missing ${name}`);
    }
    for (const name of Object.keys(response.headers)) {
      if (name.startsWith("access-control-")) wrong.push(`unexpected ${name}`);
    }
    console.log(`${wrong.length ? "FAIL" : "ok  "} ${path} ${response.status}`);
    failures.push(...wrong.map((reason) => `${path}: ${reason}`));
  }
  if (failures.length) throw new Error(failures.join("\n"));
}

const port = await freePort();
const wrangler = spawn(
  process.execPath,
  [
    "node_modules/wrangler/bin/wrangler.js", "dev", "--cwd", "edge",
    "--ip", HOST, "--port", String(port), "--inspector-port", "0",
    "--show-interactive-dev-session=false",
  ],
  // Its own process group, so stopping the group also stops the runtime it starts.
  // The test uses no location data, so do not download Cloudflare's sample of it.
  {
    cwd: ROOT,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, CLOUDFLARE_CF_FETCH_ENABLED: "false" },
  },
);
let log = "";
for (const stream of [wrangler.stdout, wrangler.stderr]) {
  stream.setEncoding("utf8").on("data", (chunk) => (log += chunk));
}
const exited = once(wrangler, "exit");

/** @param {NodeJS.Signals | 0} signal */
function signalGroup(signal) {
  if (wrangler.pid === undefined) return false;
  try {
    return process.kill(-wrangler.pid, signal);
  } catch {
    return false; // nothing left in the group
  }
}

async function stop() {
  signalGroup("SIGTERM");
  for (let i = 0; i < 50 && signalGroup(0); i++) await sleep(100);
  signalGroup("SIGKILL");
}

for (const name of /** @type {const} */ (["SIGINT", "SIGTERM", "SIGHUP"])) {
  process.once(name, () => void stop().finally(() => process.exit(1)));
}

const timeout = AbortSignal.timeout(TIMEOUT_MS);
const finished = new AbortController(); // ends the polling below as soon as the result is known
const signal = AbortSignal.any([timeout, finished.signal]);
try {
  const stopped = exited.then(() => {
    throw new Error("wrangler dev stopped early");
  });
  const ready = (async () => {
    for (;;) {
      signal.throwIfAborted();
      try {
        return await get(port, "/", signal);
      } catch {
        await sleep(200);
      }
    }
  })();
  await Promise.race([ready, stopped]);
  await Promise.race([check(port, signal), stopped]);
  console.log("smoke test passed");
} catch (error) {
  console.error(log);
  console.error(timeout.aborted ? `timed out after ${TIMEOUT_MS / 1000} seconds` : error);
  process.exitCode = 1;
} finally {
  finished.abort();
  await stop();
}
