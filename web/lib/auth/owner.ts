import type { GatewayOwner } from "@/lib/gateway/forward";

import { getAuth } from "./index";

/** Who the session cookie of this request names: a guest, an account, or nobody. */
export async function getOwner(request: Request): Promise<GatewayOwner | null> {
  const auth = await getAuth();
  const session = await auth.api.getSession({ headers: request.headers });
  if (!session) return null;
  return { id: session.user.id, kind: session.user.isAnonymous ? "guest" : "user" };
}
