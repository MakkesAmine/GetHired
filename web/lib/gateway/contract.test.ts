import { describe, expect, it, vi } from "vitest";

import openapi from "@/openapi.json";

import { resolveTarget } from "./rules";

vi.mock("@/lib/auth/owner", () => ({ getOwner: vi.fn() }));
vi.mock("@/lib/env", () => ({ webEnv: vi.fn() }));

/** What the browser must never reach: health is for the host, adopting a guest is done by the server. */
const SERVER_ONLY = new Set(["GET /api/health", "POST /api/me/adopt"]);

const addresses = Object.entries(openapi.paths).flatMap(([path, methods]) =>
  Object.keys(methods).map((method) => ({ method: method.toUpperCase(), path })),
);

const segmentsOf = (path: string) =>
  path.replace(/^\/api\//, "").replace(/\{(index|number)\}/g, "1").replace(/\{[a-z_]+\}/g, "abc").split("/");

// Twice, a method that the API had and the gateway or its route lacked was only seen in the browser.
describe("every address of the API can be reached through the gateway", () => {
  it.each(addresses.filter(({ method, path }) => !SERVER_ONLY.has(`${method} ${path}`)))(
    "$method $path",
    async ({ method, path }) => {
      const route: Record<string, unknown> = await import("@/app/backend/[...path]/route");

      expect(resolveTarget(segmentsOf(path), method)).toMatchObject({ ok: true });
      expect(route[method]).toBeTypeOf("function");
    },
  );
});
