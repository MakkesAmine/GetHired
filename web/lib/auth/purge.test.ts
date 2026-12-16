import type { Pool } from "pg";
import { describe, expect, it, vi } from "vitest";

import { createPurger } from "./purge";

const pool = () => ({ query: vi.fn(async () => ({ rowCount: 0 })) }) as unknown as Pool & { query: ReturnType<typeof vi.fn> };

describe("createPurger: at most once per interval, never in the way", () => {
  it("cleans up on the first call, then not again before the interval is over", async () => {
    const db = pool();
    let now = 1_000_000;
    const purge = createPurger(db, { intervalMs: 3_600_000, clock: () => now });

    await purge();
    await purge();
    now += 3_599_999;
    await purge();
    expect(db.query).toHaveBeenCalledTimes(1);

    now += 2;
    await purge();
    expect(db.query).toHaveBeenCalledTimes(2);
  });

  it("never throws: a clean-up that fails must not break a request, and is tried again later", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const db = pool();
    db.query.mockRejectedValueOnce(new Error("password=hunter2"));
    let now = 0;
    const purge = createPurger(db, { intervalMs: 1000, clock: () => now });

    await expect(purge()).resolves.toBeUndefined();
    now += 1001;
    await purge();

    expect(db.query).toHaveBeenCalledTimes(2);
    expect(JSON.stringify(error.mock.calls)).not.toContain("hunter2");
    error.mockRestore();
  });
});
