export const MAX_CV_BYTES = 5 * 1024 * 1024;

export type FileCheck = "ok" | "notAFile" | "tooBig";

/** Looks at a file before it is sent, to answer at once. The API checks again, on the content itself:
 * this only spares a useless upload. */
export function checkCvFile(file: File): FileCheck {
  if (file.size === 0) return "notAFile";
  if (!/^.+\.(pdf|docx)$/i.test(file.name)) return "notAFile";
  return file.size > MAX_CV_BYTES ? "tooBig" : "ok";
}
