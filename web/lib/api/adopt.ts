import { signApiToken } from "@/lib/auth/token";

export interface Moved {
  cvs: number;
  offers: number;
  matches: number;
  quizzes: number;
}

/** Tells the API that a guest has become this account: what the guest sent is now the account's.
 * Called only from the server, when Better Auth links the two; the browser cannot reach this address. */
export async function adoptGuestData(
  guestId: string,
  userId: string,
  config: { apiUrl: string; secret: string },
): Promise<Moved> {
  const token = await signApiToken({ secret: config.secret, owner: userId, kind: "user", adopt: guestId });
  const response = await fetch(`${config.apiUrl}/api/me/adopt`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}` },
    signal: AbortSignal.timeout(10_000),
  });
  if (!response.ok) throw new Error(`the API answered ${response.status}`);
  return ((await response.json()) as { moved: Moved }).moved;
}
