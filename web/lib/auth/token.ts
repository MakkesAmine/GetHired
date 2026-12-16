import { SignJWT } from "jose";

export type OwnerKind = "guest" | "user";

// What the API checks (api/auth.py): the same issuer and audience, and the same limits.
const ISSUER = "gethired-web";
const AUDIENCE = "gethired-api";
const LIFETIME_SECONDS = 120;
const MAX_OWNER_CHARACTERS = 128;
const MAX_ADDRESS_CHARACTERS = 64;
const MIN_SECRET_CHARACTERS = 32;

export interface TokenRequest {
  secret: string;
  /** Who the data belongs to: the id of the person (or of the guest). */
  owner: string;
  kind: OwnerKind;
  /** The address of the visitor, when the platform can be trusted to tell it. */
  ip?: string;
  /** A guest this account has just taken over (only an account can; only the server asks). */
  adopt?: string;
  /** Seconds since 1970; only the tests set it. */
  now?: number;
}

/** A short token that says to the API who is calling. It is signed here, on the server, and never leaves
 * it except as the header of one call: the browser never holds it. */
export async function signApiToken(request: TokenRequest): Promise<string> {
  const { secret, owner, kind, ip, adopt } = request;
  if (secret.length < MIN_SECRET_CHARACTERS) throw new Error("the secret is too short");
  if (owner.trim() === "" || owner.length > MAX_OWNER_CHARACTERS) throw new Error("the owner is not valid");
  if (ip !== undefined && (ip === "" || ip.length > MAX_ADDRESS_CHARACTERS)) {
    throw new Error("the address is not valid");
  }
  if (adopt !== undefined) {
    if (kind !== "user") throw new Error("only a user can adopt, not a guest");
    if (adopt.trim() === "" || adopt.length > MAX_OWNER_CHARACTERS) throw new Error("the owner to adopt is not valid");
  }
  const now = request.now ?? Math.floor(Date.now() / 1000);
  return new SignJWT({ kind, ...(ip ? { ip } : {}), ...(adopt ? { adopt } : {}) })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(owner)
    .setIssuer(ISSUER)
    .setAudience(AUDIENCE)
    .setIssuedAt(now)
    .setExpirationTime(now + LIFETIME_SECONDS)
    .sign(new TextEncoder().encode(secret));
}
