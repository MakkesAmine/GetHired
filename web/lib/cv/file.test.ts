import { describe, expect, it } from "vitest";

import { checkCvFile, MAX_CV_BYTES } from "./file";

const file = (name: string, size = 10, type = "") => {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
};

describe("checkCvFile", () => {
  it.each([
    ["cv.pdf", "application/pdf"],
    ["CV Final.PDF", ""],
    ["cv.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    ["mon.cv.docx", ""],
  ])("accepts %s", (name, type) => {
    expect(checkCvFile(file(name, 1000, type))).toBe("ok");
  });

  it.each(["cv.png", "cv.jpg", "cv.txt", "cv.exe", "cv", "cv.pdf.exe", ".pdf"])("refuses %s", (name) => {
    expect(checkCvFile(file(name))).toBe("notAFile");
  });

  it("refuses a file over 5 MB, and accepts one of exactly 5 MB", () => {
    expect(checkCvFile(file("cv.pdf", MAX_CV_BYTES + 1))).toBe("tooBig");
    expect(checkCvFile(file("cv.pdf", MAX_CV_BYTES))).toBe("ok");
  });

  it("refuses an empty file", () => {
    expect(checkCvFile(file("cv.pdf", 0))).toBe("notAFile");
  });
});
