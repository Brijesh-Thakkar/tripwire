import { SECURITY_HEADERS } from "./headers.ts";

/** An error in the one format every API error uses (RFC 9457). */
function problem(status: number, title: string, detail: string): Response {
  const requestId = crypto.randomUUID();
  return new Response(
    JSON.stringify({ type: "about:blank", title, status, detail, request_id: requestId }),
    {
      status,
      headers: {
        ...SECURITY_HEADERS,
        "Cache-Control": "no-store",
        "Content-Type": "application/problem+json",
        "X-Request-ID": requestId,
      },
    },
  );
}

export default {
  fetch(request: Request): Response {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith("/api/")) {
      return problem(503, "Service Unavailable", "The API is not connected yet");
    }
    return problem(404, "Not Found", "Nothing is served at this address");
  },
} satisfies ExportedHandler<Env>;
