import { format } from "@/lib/i18n/format";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId?: string,
    /** Seconds to wait, when the answer was "too many requests". */
    readonly retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The error that an answer means. Shaped like `{"error": {"code", "message", "requestId"}}` when it is ours. */
export async function parseError(response: Response): Promise<ApiError> {
  const header = response.headers.get("retry-after");
  const wait = header !== null && /^\d+$/.test(header) ? Number(header) : undefined;
  try {
    const body = (await response.json()) as { error?: { code?: unknown; message?: unknown; requestId?: unknown } };
    const { code, message, requestId } = body.error ?? {};
    if (typeof code === "string") {
      return new ApiError(
        response.status,
        code,
        typeof message === "string" ? message : "",
        typeof requestId === "string" ? requestId : undefined,
        wait,
      );
    }
  } catch {
    // Not JSON: a page of a proxy, an empty answer.
  }
  return new ApiError(response.status, `http_${response.status}`, "", undefined, wait);
}

/** What to tell the person, in the words of the page. `texts` is keyed by the codes of the API, with
 * `generic`, `network` and `reference` as well. Nothing of the original message is ever shown. */
export function describeError(error: unknown, texts: Record<string, string>): string {
  if (error instanceof ApiError) {
    const text = texts[error.code] ?? texts.generic ?? "";
    const said = format(text, { seconds: error.retryAfter ?? "" });
    const ours = error.status >= 500 && error.requestId && texts.reference;
    return ours ? `${said} ${format(texts.reference!, { id: error.requestId! })}` : said;
  }
  if (error instanceof TypeError) return texts.network ?? texts.generic ?? "";
  return texts.generic ?? "";
}
