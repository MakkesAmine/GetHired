import { describe, expect, it } from "vitest";

import { changedFields, dueState, matchesSearch, todayIso, type ApplicationFields } from "./applications";

const fields: ApplicationFields = {
  company: "Société Exemple",
  title: "Data analyst",
  location: "Tunis",
  url: "",
  status: "to_apply",
  appliedOn: "",
  nextAction: "",
  nextActionOn: "",
  notes: "",
  offerText: "",
};

describe("todayIso: the day where the person is, not in UTC", () => {
  it("writes the local date", () => {
    expect(todayIso(new Date(2026, 11, 5, 23, 59))).toBe("2026-12-05");
  });
});

describe("dueState", () => {
  it.each([
    ["2026-12-14", "sent", "overdue"],
    ["2026-12-15", "sent", "today"],
    ["2026-12-16", "sent", "later"],
    ["2026-12-01", "rejected", "closed"],
    ["2026-12-01", "abandoned", "closed"],
    [null, "sent", "none"],
    ["", "sent", "none"],
  ] as const)("%s for a %s application is %s", (date, status, expected) => {
    expect(dueState(date, status, "2026-12-15")).toBe(expected);
  });
});

describe("matchesSearch", () => {
  it("looks in the company and the position, without caring for accents or case", () => {
    expect(matchesSearch(fields, "societe")).toBe(true);
    expect(matchesSearch(fields, "DATA ANA")).toBe(true);
    expect(matchesSearch(fields, "  ")).toBe(true);
    expect(matchesSearch(fields, "marketing")).toBe(false);
  });
});

describe("changedFields: only what was changed is sent", () => {
  it("is empty when nothing changed", () => {
    expect(changedFields(fields, { ...fields })).toEqual({});
  });

  it("sends the changed texts, and an emptied date as nothing", () => {
    const before = { ...fields, nextActionOn: "2026-12-20" };

    expect(changedFields(before, { ...before, notes: "appeler", nextActionOn: "", status: "sent" })).toEqual({
      notes: "appeler",
      nextActionOn: null,
      status: "sent",
    });
  });
});
