export type VerdictKey = "high" | "good" | "middle" | "low";

/** Which sentence goes with a score. The words are in the dictionary; the thresholds are here. */
export function verdictKey(score: number): VerdictKey {
  if (score >= 85) return "high";
  if (score >= 70) return "good";
  if (score >= 50) return "middle";
  return "low";
}
