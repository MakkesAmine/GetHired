import { describe, expect, it, vi } from "vitest";

import { createApi } from "./client";
import { ApiError } from "./errors";

const ok = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const refused = (status: number, code: string) =>
  new Response(JSON.stringify({ error: { code, message: "m", requestId: "r" } }), {
    status,
    headers: { "content-type": "application/json" },
  });

function setup(...answers: Response[]) {
  const fetcher = vi.fn<typeof fetch>();
  for (const answer of answers) fetcher.mockResolvedValueOnce(answer);
  const ensureSession = vi.fn(async () => {});
  return { api: createApi(fetcher, ensureSession), fetcher, ensureSession };
}

describe("createApi", () => {
  it("sends a CV as a form, to the gateway, with the language", async () => {
    const { api, fetcher } = setup(ok({ id: "cv-1", score: 71 }, 201));
    const file = new File(["%PDF"], "cv.pdf", { type: "application/pdf" });

    const result = await api.uploadCv(file, "fr");

    expect(result).toMatchObject({ id: "cv-1" });
    const [url, init] = fetcher.mock.calls[0]!;
    expect(url).toBe("/backend/cv");
    expect(init?.method).toBe("POST");
    const form = init?.body as FormData;
    expect(form.get("language")).toBe("fr");
    expect((form.get("file") as File).name).toBe("cv.pdf");
    expect(init?.credentials).toBe("same-origin");
  });

  it("sends an offer and a comparison as JSON, in camelCase", async () => {
    const { api, fetcher } = setup(ok({ id: "o-1" }, 201), ok({ id: "m-1" }, 201));

    await api.createOffer("Data analyst wanted…");
    await api.createMatch("cv-1", "o-1", "en");

    expect(fetcher.mock.calls[0]![0]).toBe("/backend/offers");
    expect(JSON.parse(fetcher.mock.calls[0]![1]!.body as string)).toEqual({ text: "Data analyst wanted…" });
    expect(JSON.parse(fetcher.mock.calls[1]![1]!.body as string)).toEqual({ cvId: "cv-1", offerId: "o-1", language: "en" });
    expect((fetcher.mock.calls[1]![1]!.headers as Record<string, string>)["content-type"]).toBe("application/json");
  });

  it("opens a guest session, then asks again once, when there is no session yet", async () => {
    const { api, fetcher, ensureSession } = setup(refused(401, "authentication_required"), ok({ id: "cv-1" }, 201));

    await api.uploadCv(new File(["x"], "cv.pdf"), "fr");

    expect(ensureSession).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("does not open a guest session for a mere read", async () => {
    const { api, fetcher, ensureSession } = setup(refused(401, "authentication_required"));

    await expect(api.getCv("0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b")).rejects.toMatchObject({ code: "authentication_required" });

    expect(ensureSession).not.toHaveBeenCalled();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("does not loop when the session does not help", async () => {
    const { api, fetcher } = setup(refused(401, "authentication_required"), refused(401, "authentication_required"));

    await expect(api.uploadCv(new File(["x"], "cv.pdf"), "fr")).rejects.toMatchObject({ code: "authentication_required" });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("throws the error of the API, with its code and request number", async () => {
    const { api } = setup(refused(413, "file_too_large"));

    await expect(api.uploadCv(new File(["x"], "cv.pdf"), "fr")).rejects.toEqual(expect.any(ApiError));
  });

  it("reads a CV again by its identifier, and refuses an identifier that is not one", async () => {
    const { api, fetcher } = setup(ok({ id: "cv-1" }));

    await api.getCv("0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b");

    expect(fetcher.mock.calls[0]![0]).toBe("/backend/cv/0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b");
    await expect(api.getCv("../me")).rejects.toThrow(/identifier/);
  });

  it("creates a quiz, reads it, asks for the next question, answers it and reads the result", async () => {
    const { api, fetcher } = setup(ok({ id: "q-1" }, 201), ok({ id: "q-1" }), ok({ state: "preparing" }, 202), ok({ number: 1 }), ok({ right: 1 }));
    const id = "0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b";

    await api.createQuiz("cv-1", "o-1", "fr");
    await api.getQuiz(id);
    expect(await api.nextQuestion(id)).toEqual({ state: "preparing" }); // 202 is an answer, not an error
    await api.answer(id, 1, null);
    await api.getResult(id);

    const calls = fetcher.mock.calls.map(([url, init]) => [url, init?.method]);
    expect(calls).toEqual([
      ["/backend/quizzes", "POST"],
      [`/backend/quizzes/${id}`, "GET"],
      [`/backend/quizzes/${id}/next`, "GET"],
      [`/backend/quizzes/${id}/answers`, "POST"],
      [`/backend/quizzes/${id}/result`, "GET"],
    ]);
    expect(JSON.parse(fetcher.mock.calls[0]![1]!.body as string)).toEqual({ cvId: "cv-1", offerId: "o-1", language: "fr" });
    expect(JSON.parse(fetcher.mock.calls[3]![1]!.body as string)).toEqual({ number: 1, choice: null });
  });

  it("reports a question: the API answers with nothing, and that is fine", async () => {
    const { api, fetcher } = setup(new Response(null, { status: 204 }));

    await expect(api.reportQuestion("0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b", 3)).resolves.toBeUndefined();

    expect(fetcher.mock.calls[0]![0]).toBe("/backend/quizzes/0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b/items/3/report");
  });

  it("refuses a question number that is not one", async () => {
    const { api } = setup();

    await expect(api.reportQuestion("0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b", 1.5)).rejects.toThrow(/number/);
  });

  it("manages the profile and the applications with the right method and address", async () => {
    const id = "0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b";
    const { api, fetcher } = setup(ok({}), ok({}), ok({ items: [] }), ok({ id }), ok({ id }, 201), ok({ id }), new Response(null, { status: 204 }), ok({}), ok({ deleted: {} }));

    await api.getProfile();
    await api.saveProfile({ fullName: "A", email: "", phone: "", city: "", links: [] });
    await api.listApplications();
    await api.getApplication(id);
    await api.createApplication({ company: "A", title: "B" });
    await api.updateApplication(id, { status: "sent" });
    await api.deleteApplication(id);
    await api.getStats();
    await api.eraseEverything();

    expect(fetcher.mock.calls.map(([url, init]) => `${init?.method} ${url}`)).toEqual([
      "GET /backend/profile",
      "PUT /backend/profile",
      "GET /backend/applications",
      `GET /backend/applications/${id}`,
      "POST /backend/applications",
      `PATCH /backend/applications/${id}`,
      `DELETE /backend/applications/${id}`,
      "GET /backend/applications/stats",
      "DELETE /backend/me/all",
    ]);
  });

  it("downloads the data as a file, and reports a refusal like any other error", async () => {
    const { api } = setup(ok({ profile: {} }), refused(429, "rate_limited"));

    const blob = await api.exportData();
    expect(JSON.parse(await blob.text())).toEqual({ profile: {} });
    await expect(api.exportData()).rejects.toMatchObject({ code: "rate_limited" });
  });

  it("erases the data of the person with DELETE", async () => {
    const { api, fetcher } = setup(ok({ deleted: { cvs: 1, offers: 0, matches: 0, quizzes: 0 } }));

    const result = await api.eraseMyData();

    expect(fetcher.mock.calls[0]![0]).toBe("/backend/me/data");
    expect(fetcher.mock.calls[0]![1]?.method).toBe("DELETE");
    expect(result.deleted.cvs).toBe(1);
  });

  it("asks, reads, decides and removes the rewrites of a CV", async () => {
    const kept = { id: "r-1", cvId: "cv-1", model: "m", lines: [], createdAt: "" };
    const { api, fetcher } = setup(ok(kept), ok(kept), ok(kept), new Response(null, { status: 204 }));

    await api.proposeRewrites("cv-1");
    await api.getRewrites("cv-1");
    await api.chooseLine("r-1", 0, "accepted", "Mes mots");
    await api.removeRewrites("r-1");

    expect(fetcher.mock.calls.map(([url, init]) => `${init?.method} ${url}`)).toEqual([
      "POST /backend/cv/cv-1/rewrites",
      "GET /backend/cv/cv-1/rewrites",
      "PATCH /backend/rewrites/r-1/lines/0",
      "DELETE /backend/rewrites/r-1",
    ]);
    expect(JSON.parse(fetcher.mock.calls[2]![1]!.body as string)).toEqual({ choice: "accepted", text: "Mes mots" });
  });

  it("says there are no rewrites yet with null, not with an error", async () => {
    const { api } = setup(refused(404, "rewrite_not_found"), refused(403, "account_required"));

    expect(await api.getRewrites("cv-1")).toBeNull();
    await expect(api.getRewrites("cv-1")).rejects.toMatchObject({ code: "account_required" });
  });
});
