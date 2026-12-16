import { describe, expect, it } from "vitest";

import { verdictKey } from "./verdict";

describe("verdictKey", () => {
  it.each([
    [0, "low"], [49, "low"], [50, "middle"], [69, "middle"], [70, "good"], [84, "good"], [85, "high"], [100, "high"],
  ])("%i -> %s", (score, expected) => {
    expect(verdictKey(score)).toBe(expected);
  });

  it("treats a number out of range like the nearest end", () => {
    expect(verdictKey(-5)).toBe("low");
    expect(verdictKey(250)).toBe("high");
  });
});
