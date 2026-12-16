// The colors of both themes are checked for contrast (WCAG 2.2): 4.5:1 for text, 3:1 for what marks the focus.
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const css = readFileSync(path.resolve(__dirname, "../app/globals.css"), "utf8");

function tokens(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  const body = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries([...body.matchAll(/--([\w-]+):(#[0-9A-Fa-f]{6})/g)].map((match) => [match[1]!, match[2]!]));
}

const dark = tokens(":root{");
const light = { ...dark, ...tokens("[data-theme=light]{") };

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((index) => {
    const channel = parseInt(hex.slice(index, index + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function ratio(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high! + 0.05) / (low! + 0.05);
}

const TEXT = [
  ["text", "bg"], ["text", "surface"], ["text", "surface-2"], ["muted", "bg"], ["muted", "surface"],
  ["muted", "surface-2"], ["tick", "surface-2"], ["pen", "surface-2"], ["amber-ink", "surface"], ["btn-ink", "btn"],
] as const;

describe.each([["dark", dark], ["light", light]] as const)("the %s theme", (_name, theme) => {
  it.each(TEXT)("%s on %s is readable (4.5:1)", (foreground, background) => {
    expect(ratio(theme[foreground]!, theme[background]!)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["bg", "surface", "surface-2"])("the focus ring stands out from %s (3:1)", (background) => {
    expect(theme.focus).toBeDefined();
    expect(ratio(theme.focus!, theme[background]!)).toBeGreaterThanOrEqual(3);
  });
});

it("uses the focus color for every focus style, not the decorative amber", () => {
  const rules = css.split("\n").filter((line) => /:focus(-visible)?\{/.test(line) && !line.startsWith(".skip"));

  expect(rules.length).toBeGreaterThan(0);
  for (const rule of rules) expect(rule).toContain("var(--focus)");
});
