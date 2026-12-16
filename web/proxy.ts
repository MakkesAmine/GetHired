import { NextResponse, type NextRequest } from "next/server";

import { localeRedirect } from "@/lib/i18n/redirect";
import { securityHeaders } from "@/lib/security/csp";

/** Runs before every page: sends a path without a language to `/fr` or `/en`, and gives the page its
 * content security policy, with a new nonce for each request. The gateway and the sign-in routes are not pages. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const target = localeRedirect(pathname, search, request.headers.get("accept-language"), request.cookies.get("lang")?.value);
  if (target) return NextResponse.redirect(new URL(target, request.url));

  const nonce = btoa(crypto.randomUUID());
  const headers = securityHeaders({ nonce, development: process.env.NODE_ENV !== "production" });
  const forwarded = new Headers(request.headers);
  forwarded.set("x-nonce", nonce);
  forwarded.set("content-security-policy", headers["content-security-policy"]!);

  const response = NextResponse.next({ request: { headers: forwarded } });
  for (const [name, value] of Object.entries(headers)) response.headers.set(name, value);
  return response;
}

export const config = {
  // Not the gateway (its bodies must not be buffered), not the sign-in routes, not the files of the build.
  matcher: ["/((?!backend|api|_next/static|_next/image|favicon.ico|.*\\..*).*)"],
};
