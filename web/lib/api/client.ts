import { ApiError, parseError } from "./errors";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type CvAnalysis = Schemas["CvAnalysis"];
export type OfferAnalysis = Schemas["OfferAnalysis"];
export type MatchResult = Schemas["MatchResult"];
export type Me = Schemas["Me"];
export type Erased = Schemas["Erased"];
export type QuizState = Schemas["QuizState"];
export type NextQuestion = Schemas["NextQuestion"];
export type AskedQuestion = Schemas["AskedQuestion"];
export type AnswerOut = Schemas["AnswerOut"];
export type QuizResult = Schemas["QuizResult"];
export type Language = "fr" | "en";

const IDENTIFIER = /^[A-Za-z0-9_-]{1,64}$/;

function identifier(value: string): string {
  if (!IDENTIFIER.test(value)) throw new Error("not an identifier");
  return value;
}

function questionNumber(value: number): number {
  if (!Number.isInteger(value) || value < 1 || value > 99) throw new Error("not a question number");
  return value;
}

/** What the browser says to the API, through the gateway (`/backend/...`). The browser never holds a token:
 * the cookie of the session is enough, and the server signs the rest. */
export function createApi(fetcher: typeof fetch = (...args) => fetch(...args), ensureSession: () => Promise<void>) {
  async function request<T>(path: string, init: () => RequestInit): Promise<T> {
    for (let attempt = 0; ; attempt++) {
      const options = init();
      const response = await fetcher(`/backend/${path}`, { credentials: "same-origin", ...options });
      if (response.ok) return (response.status === 204 ? undefined : await response.json()) as T;
      const error = await parseError(response);
      // Nobody is signed in yet and the person is sending something: open a guest session (no form, no
      // e-mail) and ask once more. A mere read never opens one: it would make a guest of every visitor.
      if (attempt === 0 && error.code === "authentication_required" && options.method === "POST") {
        await ensureSession();
        continue;
      }
      throw error;
    }
  }

  const json = (method: string, body: unknown) => (): RequestInit => ({
    method,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });

  return {
    uploadCv: (file: File, language: Language) =>
      request<CvAnalysis>("cv", () => {
        const form = new FormData(); // built again at each attempt: a body is read once
        form.append("file", file);
        form.append("language", language);
        return { method: "POST", body: form };
      }),
    getCv: async (id: string) => request<CvAnalysis>(`cv/${identifier(id)}`, () => ({ method: "GET" })),
    createOffer: (text: string) => request<OfferAnalysis>("offers", json("POST", { text })),
    getOffer: async (id: string) => request<OfferAnalysis>(`offers/${identifier(id)}`, () => ({ method: "GET" })),
    createMatch: (cvId: string, offerId: string, language: Language) =>
      request<MatchResult>("matches", json("POST", { cvId, offerId, language })),
    getMatch: async (id: string) => request<MatchResult>(`matches/${identifier(id)}`, () => ({ method: "GET" })),
    createQuiz: (cvId: string, offerId: string, language: Language) =>
      request<QuizState>("quizzes", json("POST", { cvId, offerId, language })),
    getQuiz: async (id: string) => request<QuizState>(`quizzes/${identifier(id)}`, () => ({ method: "GET" })),
    nextQuestion: async (id: string) => request<NextQuestion>(`quizzes/${identifier(id)}/next`, () => ({ method: "GET" })),
    answer: async (id: string, number: number, choice: number | null) =>
      request<AnswerOut>(`quizzes/${identifier(id)}/answers`, json("POST", { number, choice })),
    getResult: async (id: string) => request<QuizResult>(`quizzes/${identifier(id)}/result`, () => ({ method: "GET" })),
    reportQuestion: async (id: string, number: number) =>
      request<void>(`quizzes/${identifier(id)}/items/${questionNumber(number)}/report`, () => ({ method: "POST" })),
    getMe: () => request<Me>("me", () => ({ method: "GET" })),
    eraseMyData: () => request<Erased>("me/data", () => ({ method: "DELETE" })),
  };
}

export type Api = ReturnType<typeof createApi>;
export { ApiError };
