import type { NextConfig } from "next";

// Pages are drawn at each request: the content security policy has a new nonce each time, and what a page
// shows depends on who is signed in. So no `cacheComponents`.
const config: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
