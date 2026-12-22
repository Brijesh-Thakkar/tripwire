import { describe, expect, test } from "vitest";

import { SECURITY_HEADERS } from "../src/headers.ts";
import worker from "../src/index.ts";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

function send(path: string, init?: RequestInit): Response {
  return worker.fetch(new Request(`https://tripwire.example${path}`, init));
}

describe.each([
  ["GET", "/api/v1/overview", 503, "Service Unavailable", "The API is not connected yet"],
  ["POST", "/api/v1/decisions", 503, "Service Unavailable", "The API is not connected yet"],
  ["GET", "/api/", 503, "Service Unavailable", "The API is not connected yet"],
  ["GET", "/missing", 404, "Not Found", "Nothing is served at this address"],
  ["GET", "/apiary", 404, "Not Found", "Nothing is served at this address"],
])("%s %s", (method, path, status, title, detail) => {
  test(`returns ${String(status)} as problem+json with a request ID`, async () => {
    const response = send(path, { method });
    expect(response.status).toBe(status);
    expect(response.headers.get("Content-Type")).toBe("application/problem+json");

    const requestId = response.headers.get("X-Request-ID");
    expect(requestId).toMatch(UUID);
    expect(await response.json()).toEqual({
      type: "about:blank",
      title,
      status,
      detail,
      request_id: requestId,
    });
  });

  test("is never cached", () => {
    expect(send(path, { method }).headers.get("Cache-Control")).toBe("no-store");
  });

  test("carries every SEC-22 header and no CORS header", () => {
    const { headers } = send(path, { method, headers: { Origin: "https://other.example" } });
    for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
      expect(headers.get(name)).toBe(value);
    }
    expect([...headers.keys()].filter((name) => name.startsWith("access-control-"))).toEqual([]);
  });
});

test("each request gets its own ID", () => {
  const ids = [send("/api/a"), send("/api/a")].map((r) => r.headers.get("X-Request-ID"));
  expect(ids[0]).not.toBe(ids[1]);
});
