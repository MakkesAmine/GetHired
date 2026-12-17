import { describe, expect, it } from "vitest";

import { emptyDraft, toData, toDraft } from "./resume";

describe("the form of a CV and its data", () => {
  it("turns text areas into lines and lists, without the blanks", () => {
    const draft = emptyDraft();
    draft.headline = "  Data analyst ";
    draft.experiences = [{ title: "Intern", organisation: "", city: "", start: "2025", end: "", lines: "Built a tool\n\n  Wrote tests \n" }];
    draft.skills = [{ name: "Tools", items: "Python, SQL,, Docker," }];
    draft.certifications = "One\n\nTwo";

    const data = toData(draft);

    expect(data.headline).toBe("Data analyst");
    expect(data.experiences[0]!.lines).toEqual(["Built a tool", "Wrote tests"]);
    expect(data.skills).toEqual([{ name: "Tools", items: ["Python", "SQL", "Docker"] }]);
    expect(data.certifications).toEqual(["One", "Two"]);
  });

  it("leaves out entries with nothing written, so that they are not saved", () => {
    const draft = emptyDraft();
    draft.experiences = [{ title: "", organisation: " ", city: "", start: "", end: "", lines: "" }];
    draft.skills = [{ name: "Empty", items: " , " }];
    draft.languages = [{ name: "", level: "B2" }];

    expect(toData(draft)).toMatchObject({ experiences: [], skills: [], languages: [] });
  });

  it("comes back from the data as it was written", () => {
    const data = toData({
      ...emptyDraft(),
      summary: "Summary",
      education: [{ title: "Degree", organisation: "School", city: "Tunis", start: "2021", end: "2026", lines: "Line A\nLine B" }],
      languages: [{ name: "French", level: "C1" }],
      first: "education",
    });

    expect(toData(toDraft(data))).toEqual(data);
  });

  it("reads data with missing parts", () => {
    expect(toDraft({})).toEqual(emptyDraft());
  });
});
