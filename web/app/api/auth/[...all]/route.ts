import { after } from "next/server";

import { cleanUp, getAuth } from "@/lib/auth";

async function handle(request: Request): Promise<Response> {
  try {
    const response = await (await getAuth()).handler(request);
    after(cleanUp); // old guests and never-verified accounts, at most once an hour
    return response;
  } catch (error) {
    // Say what kind of failure it is, never what was in it.
    console.error("[auth] the handler failed:", error instanceof Error ? error.name : "unknown error");
    return Response.json({ error: { code: "internal_error", message: "Something went wrong on our side." } }, { status: 500 });
  }
}

export { handle as GET, handle as POST };
