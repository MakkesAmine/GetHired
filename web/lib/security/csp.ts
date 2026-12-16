const NONCE = /^[A-Za-z0-9+/=_-]{8,}$/;

export interface CspOptions {
  nonce: string;
  development: boolean;
}

/** The content security policy of a page. A script runs only if it is ours or carries this request's nonce.
 * Next.js, in development, needs `eval` and a socket to reload the page; in production, neither. */
export function buildCsp({ nonce, development }: CspOptions): string {
  if (!NONCE.test(nonce)) throw new Error("the nonce is not valid");
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ""}`,
    // In development, Next.js writes `<style>` elements for hot reload that carry no nonce (and a nonce would
    // make `'unsafe-inline'` void): so development allows inline styles, production keeps to the nonce.
    development ? "style-src 'self' 'unsafe-inline'" : `style-src 'self' 'nonce-${nonce}'`,
    development ? "style-src-elem 'self' 'unsafe-inline'" : `style-src-elem 'self' 'nonce-${nonce}'`,
    // The style attributes that React writes for the animations (variables, widths): they cannot run code.
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    `connect-src 'self'${development ? " ws: wss:" : ""}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export function securityHeaders(options: CspOptions): Record<string, string> {
  return {
    "content-security-policy": buildCsp(options),
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    ...(options.development ? {} : { "strict-transport-security": "max-age=63072000; includeSubDomains" }),
  };
}
