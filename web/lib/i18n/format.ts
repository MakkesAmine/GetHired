/** Puts values in a text that has `{name}` holes. A hole with no value stays empty, never "undefined". */
export function format(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ""));
}
