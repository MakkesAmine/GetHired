import { getOwner } from "@/lib/auth/owner";
import { webEnv } from "@/lib/env";
import { handleGatewayRequest } from "@/lib/gateway/forward";

// The longest a function may run on the free plan of Vercel; GATEWAY_TIMEOUT_SECONDS says how much of it is used.
export const maxDuration = 300;

async function handle(request: Request, context: { params: Promise<{ path: string[] }> }): Promise<Response> {
  try {
    const env = webEnv();
    const { path } = await context.params;
    return await handleGatewayRequest(request, path, {
      apiUrl: env.apiUrl,
      secret: env.authSecret,
      siteOrigin: new URL(env.siteUrl).origin,
      trustProxyHeaders: env.trustProxyHeaders,
      timeoutMs: env.gatewayTimeoutSeconds * 1000,
      getOwner,
    });
  } catch (error) {
    console.error("[gateway] failed:", error instanceof Error ? error.name : "unknown error");
    return Response.json({ error: { code: "internal_error", message: "Something went wrong on our side." } }, { status: 500 });
  }
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
