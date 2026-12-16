import { ensureGuestSession } from "@/lib/auth/client";

import { createApi } from "./client";

/** The API as the pages use it: calls go to the gateway, and a guest session opens by itself when needed. */
export const api = createApi(undefined, ensureGuestSession);
