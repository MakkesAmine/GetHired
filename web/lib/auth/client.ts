import { anonymousClient } from "better-auth/client/plugins";
import { createAuthClient } from "better-auth/react";

/** Better Auth in the browser: same origin, so `/api/auth`. */
export const authClient = createAuthClient({ plugins: [anonymousClient()] });

/** Makes sure there is a session, opening a guest one if need be: no form, no e-mail, nothing asked. */
export async function ensureGuestSession(): Promise<void> {
  const current = await authClient.getSession();
  if (current.data) return;
  const result = await authClient.signIn.anonymous();
  if (result.error) throw new Error("could not open a guest session");
}
