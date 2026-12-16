// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";

import { forgetWork, rememberWork, recallWork } from "./storage";

beforeEach(() => localStorage.clear());

describe("what the browser remembers, to pick up where the person was", () => {
  it("remembers the identifiers, nothing else", () => {
    rememberWork({ cvId: "cv-1", offerId: "o-1", matchId: "m-1" });

    expect(recallWork()).toEqual({ cvId: "cv-1", offerId: "o-1", matchId: "m-1" });
    const raw = localStorage.getItem("gethired:v1:work")!;
    expect(Object.keys(JSON.parse(raw)).sort()).toEqual(["cvId", "matchId", "offerId", "savedAt"].sort());
  });

  it("merges: remembering the offer keeps the CV", () => {
    rememberWork({ cvId: "cv-1" });
    rememberWork({ offerId: "o-1" });

    expect(recallWork()).toEqual({ cvId: "cv-1", offerId: "o-1" });
  });

  it("a new CV starts again: its offer and comparison are not the old ones", () => {
    rememberWork({ cvId: "cv-1", offerId: "o-1", matchId: "m-1" });
    rememberWork({ cvId: "cv-2" });

    expect(recallWork()).toEqual({ cvId: "cv-2" });
  });

  it("forgets on request", () => {
    rememberWork({ cvId: "cv-1" });
    forgetWork();

    expect(recallWork()).toBeNull();
  });

  it.each(["not json", "[]", '"x"', "null", '{"cvId":42}', '{"cvId":"../x"}', '{"cvId":"a b"}'])(
    "ignores what it cannot trust: %s",
    (raw) => {
      localStorage.setItem("gethired:v1:work", raw);

      expect(recallWork()).toBeNull();
    },
  );

  it("does not fail when the storage is not available", () => {
    const original = Storage.prototype.getItem;
    Storage.prototype.getItem = () => {
      throw new Error("blocked");
    };
    try {
      expect(recallWork()).toBeNull();
    } finally {
      Storage.prototype.getItem = original;
    }
  });
});
