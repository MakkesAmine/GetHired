import { describe, expect, it, vi } from "vitest";

import { METHODS } from "./rules";

vi.mock("@/lib/auth/owner", () => ({ getOwner: vi.fn() }));
vi.mock("@/lib/env", () => ({ webEnv: vi.fn() }));

describe("the gateway route", () => {
  // The rules can allow a method that the route does not answer: Next then says 405 before any rule is read.
  it("answers every method the rules allow", async () => {
    const route: Record<string, unknown> = await import("@/app/backend/[...path]/route");

    expect([...METHODS].filter((method) => typeof route[method] !== "function")).toEqual([]);
  });
});
