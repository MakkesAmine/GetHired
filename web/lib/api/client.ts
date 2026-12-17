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
export type Profile = Schemas["ProfileOut"];
export type ApplicationSummary = Schemas["ApplicationSummary"];
export type Application = Schemas["ApplicationOut"];
export type ApplicationStats = Schemas["ApplicationStats"];
export type NewApplication = Partial<Schemas["ApplicationIn"]> & { company: string; title: string };
export type ApplicationChange = Partial<Schemas["ApplicationPatch"]>;
export type ApplicationStatus = ApplicationSummary["status"];
export type Rewrites = Schemas["RewriteOut"];
export type RewriteLine = Schemas["RewriteLine"];
export type LineChoice = RewriteLine["choice"];
export type Letter = Schemas["LetterOut"];
export type LetterSummary = Schemas["LetterSummary"];
export type LetterTone = Letter["tone"];
export type NewLetter = Schemas["LetterIn"];
export type LetterChange = Partial<Schemas["LetterPatch"]>;
export type ResumeData = Schemas["Resume"];
export type ResumeEntry = Schemas["Entry"];
export type Resume = Schemas["ResumeOut"];
export type ResumeSummary = Schemas["ResumeSummary"];
export type NewResume = Schemas["ResumeIn"];
export type ResumeSave = Schemas["ResumeSave"];
export type ResumeScore = Schemas["ScoreOut"];
export type ResumeDraft = Schemas["DraftOut"];
export type Country = Resume["country"];
export type Adaptation = Schemas["AdaptOut"];
export type AdaptChange = Schemas["ChangeOut"];
export type MatchScore = Schemas["MatchScoreOut"];
export type OfferTarget = { offerText: string; company?: string; title?: string };
export type Language = "fr" | "en";

const IDENTIFIER = /^[A-Za-z0-9_-]{1,64}$/;

function identifier(value: string): string {
  if (!IDENTIFIER.test(value)) throw new Error("not an identifier");
  return value;
}

function lineNumber(value: number): number {
  if (!Number.isInteger(value) || value < 0 || value > 99) throw new Error("not a line number");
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

  async function download(path: string): Promise<Blob> {
    const response = await fetcher(`/backend/${path}`, { credentials: "same-origin", method: "GET" });
    if (!response.ok) throw await parseError(response);
    return response.blob();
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
    getProfile: () => request<Profile>("profile", () => ({ method: "GET" })),
    saveProfile: (profile: Profile) => request<Profile>("profile", json("PUT", profile)),
    listApplications: () => request<{ items: ApplicationSummary[] }>("applications", () => ({ method: "GET" })),
    getApplication: async (id: string) => request<Application>(`applications/${identifier(id)}`, () => ({ method: "GET" })),
    createApplication: (body: NewApplication) => request<Application>("applications", json("POST", body)),
    updateApplication: async (id: string, changes: ApplicationChange) =>
      request<Application>(`applications/${identifier(id)}`, json("PATCH", changes)),
    deleteApplication: async (id: string) =>
      request<void>(`applications/${identifier(id)}`, () => ({ method: "DELETE" })),
    getStats: () => request<ApplicationStats>("applications/stats", () => ({ method: "GET" })),
    proposeRewrites: async (cvId: string) =>
      request<Rewrites>(`cv/${identifier(cvId)}/rewrites`, () => ({ method: "POST" })),
    /** What was proposed for this CV, or null when nothing has been asked yet. */
    getRewrites: async (cvId: string): Promise<Rewrites | null> => {
      try {
        return await request<Rewrites>(`cv/${identifier(cvId)}/rewrites`, () => ({ method: "GET" }));
      } catch (error) {
        if (error instanceof ApiError && error.code === "rewrite_not_found") return null;
        throw error;
      }
    },
    chooseLine: async (id: string, index: number, choice: LineChoice, text?: string) =>
      request<Rewrites>(`rewrites/${identifier(id)}/lines/${lineNumber(index)}`, json("PATCH", { choice, text: text || null })),
    removeRewrites: async (id: string) => request<void>(`rewrites/${identifier(id)}`, () => ({ method: "DELETE" })),
    createLetter: (body: NewLetter) => request<Letter>("letters", json("POST", body)),
    listLetters: () => request<{ items: LetterSummary[] }>("letters", () => ({ method: "GET" })),
    getLetter: async (id: string) => request<Letter>(`letters/${identifier(id)}`, () => ({ method: "GET" })),
    updateLetter: async (id: string, changes: LetterChange) => request<Letter>(`letters/${identifier(id)}`, json("PATCH", changes)),
    deleteLetter: async (id: string) => request<void>(`letters/${identifier(id)}`, () => ({ method: "DELETE" })),
    letterFile: async (id: string, kind: "pdf" | "docx") => download(`letters/${identifier(id)}/${kind}`),
    listResumes: () => request<{ items: ResumeSummary[] }>("resumes", () => ({ method: "GET" })),
    getResume: async (id: string) => request<Resume>(`resumes/${identifier(id)}`, () => ({ method: "GET" })),
    createResume: (body: NewResume) => request<Resume>("resumes", json("POST", body)),
    saveResume: async (id: string, body: ResumeSave) => request<Resume>(`resumes/${identifier(id)}`, json("PUT", body)),
    deleteResume: async (id: string) => request<void>(`resumes/${identifier(id)}`, () => ({ method: "DELETE" })),
    scoreResume: (data: ResumeData, language: Language) => request<ResumeScore>("resumes/score", json("POST", { data, language })),
    resumeFromCv: async (cvId: string) => request<ResumeDraft>("resumes/from-cv", json("POST", { cvId: identifier(cvId) })),
    importResume: (file: File, language: Language) =>
      request<ResumeDraft>("resumes/import", () => {
        const form = new FormData(); // built again at each attempt: a body is read once
        form.append("file", file);
        form.append("language", language);
        return { method: "POST", body: form };
      }),
    resumeFile: async (id: string, kind: "pdf" | "docx") => download(`resumes/${identifier(id)}/${kind}`),
    adaptResume: (data: ResumeData, language: Language, target: OfferTarget) =>
      request<Adaptation>("resumes/adapt", json("POST", { data, language, company: "", title: "", ...target })),
    matchResume: (data: ResumeData, language: Language, offerText: string) =>
      request<MatchScore>("resumes/match", json("POST", { data, language, offerText })),
    exportData: () => download("me/export"),
    eraseEverything: () => request<{ deleted: Record<string, number> }>("me/all", () => ({ method: "DELETE" })),
    getMe: () => request<Me>("me", () => ({ method: "GET" })),
    eraseMyData: () => request<Erased>("me/data", () => ({ method: "DELETE" })),
  };
}

export type Api = ReturnType<typeof createApi>;
export { ApiError };
