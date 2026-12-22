import { readFileSync } from "node:fs";

import { describe, expect, test } from "vitest";

import { renderHeadersFile, SECURITY_HEADERS } from "../src/headers.ts";

const TURNSTILE = "https://challenges.cloudflare.com";

const csp = new Map(
  (SECURITY_HEADERS["Content-Security-Policy"] ?? "").split("; ").map((directive) => {
    const [name = "", ...sources] = directive.split(" ");
    return [name, sources] as const;
  }),
);

describe("Content-Security-Policy", () => {
  test("starts at 'none'", () => {
    expect(SECURITY_HEADERS["Content-Security-Policy"]).toMatch(/^default-src 'none';/);
  });

  test("allows only 'none', 'self' and Turnstile", () => {
    for (const source of [...csp.values()].flat()) {
      expect(["'none'", "'self'", TURNSTILE]).toContain(source);
    }
  });

  test("allows Turnstile only for scripts and frames", () => {
    const names = [...csp].filter(([, sources]) => sources.includes(TURNSTILE)).map(([n]) => n);
    expect(names).toEqual(["script-src", "frame-src"]);
  });

  test("cannot be framed", () => {
    expect(csp.get("frame-ancestors")).toEqual(["'none'"]);
  });
});

test("the other SEC-22 headers are set", () => {
  expect(SECURITY_HEADERS["Strict-Transport-Security"]).toMatch(/^max-age=31536000\b/);
  expect(SECURITY_HEADERS["X-Content-Type-Options"]).toBe("nosniff");
  expect(SECURITY_HEADERS["Referrer-Policy"]).toBe("no-referrer");
});

test("the Permissions-Policy turns every listed feature off", () => {
  const features = (SECURITY_HEADERS["Permissions-Policy"] ?? "").split(", ");
  expect(features).toEqual(expect.arrayContaining(["camera=()", "microphone=()", "payment=()"]));
  for (const feature of features) {
    expect(feature).toMatch(/^[a-z-]+=\(\)$/);
  }
});

test("no unsafe- value and no CORS header anywhere", () => {
  expect(JSON.stringify(SECURITY_HEADERS)).not.toMatch(/unsafe-|access-control-/i);
});

describe("web/public/_headers", () => {
  const file = readFileSync(new URL("../../web/public/_headers", import.meta.url), "utf8");

  test("matches the source exactly", () => {
    expect(file).toBe(renderHeadersFile());
  });

  test("stays under Cloudflare's 2,000 characters a line", () => {
    for (const line of file.split("\n")) {
      expect(line.length).toBeLessThanOrEqual(2000);
    }
  });
});
