/** Gives the person a file the page received (the browser saves it under `name`). */
export function saveFile(blob: Blob, name: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  // Freed on the next turn: some browsers read the address after the click returns.
  setTimeout(() => URL.revokeObjectURL(link.href), 0);
}

/** A file name from a title or a company: letters and figures, no accent, joined by dashes. */
export function slug(text: string): string {
  const plain = text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  return plain.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
}
