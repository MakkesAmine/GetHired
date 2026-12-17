// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Resume, ResumeScore } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { DRAFT_KEY, ResumeEditor, type EditorApi } from "./ResumeEditor";

const push = vi.fn();
const replace = vi.fn();
const saved = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace, refresh: vi.fn() }) }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));
vi.mock("@/lib/download", async (original) => ({
  ...(await original<typeof import("@/lib/download")>()),
  saveFile: (_blob: Blob, name: string) => saved(name),
}));

const resume: Resume = {
  id: "r-1", name: "Mon CV", language: "fr", country: "fr", version: 3,
  createdAt: "2026-12-16T10:00:00Z", updatedAt: "2026-12-16T10:00:00Z",
  data: {
    headline: "Analyste", summary: "", interests: "", first: "experiences",
    experiences: [{ title: "Stage", organisation: "Exemple", city: "", start: "2025", end: "", lines: ["rapports de vente"] }],
  },
};

const score: ResumeScore = {
  score: 64,
  categories: [{ name: "achievements", label: "Résultats", points: 10, maximum: 25 }],
  advice: ["Ajoutez des chiffres."],
  lines: [{ text: "rapports de vente", problems: ["no_action_verb", "no_figure"] }],
  blocks: [{ kind: "heading", text: "Expérience professionnelle" }, { kind: "bullet", text: "rapports de vente" }],
};

function fakeApi(over: Partial<EditorApi> = {}) {
  return {
    getResume: vi.fn(async () => resume),
    saveResume: vi.fn(async (_id: string, body: object) => ({ ...resume, ...body, version: 4 })),
    createResume: vi.fn(async (body: object) => ({ ...resume, ...body, id: "r-2", version: 1 })),
    deleteResume: vi.fn(async () => {}),
    scoreResume: vi.fn(async () => score),
    resumeFile: vi.fn(async () => new Blob(["x"])),
    getProfile: vi.fn(async () => ({ fullName: "", email: "", phone: "", city: "Tunis", links: [] })),
    saveProfile: vi.fn(async (profile: object) => profile),
    ...over,
  } as unknown as EditorApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await flush();
};
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const open = async (api = fakeApi(), id: string | null = "r-1") => {
  render(<ResumeEditor lang="fr" id={id ?? undefined} dict={fr.resumes} errors={fr.errors} client={api} scoreDelay={0} />);
  await flush();
  await flush();
  return api;
};

afterEach(() => {
  cleanup();
  push.mockClear();
  replace.mockClear();
  saved.mockClear();
  sessionStorage.clear();
});

describe("the editor of a CV", () => {
  it("shows the CV, its note, what to improve and the preview", async () => {
    await open();

    expect(screen.getByLabelText(fr.resumes.headline)).toHaveValue("Analyste");
    expect(screen.getByTestId("score")).toHaveTextContent("64");
    expect(screen.getByText("Ajoutez des chiffres.")).toBeInTheDocument();
    expect(screen.getByText(/Sans verbe d'action/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: fr.resumes.preview })).toHaveTextContent("Expérience professionnelle");
  });

  it("keeps the delete button with Save, where it is seen without scrolling", async () => {
    await open();

    const card = screen.getByRole("button", { name: fr.resumes.save }).closest(".card") as HTMLElement;
    expect(card).toContainElement(screen.getByRole("button", { name: fr.resumes.remove }));
    expect(screen.getByRole("link", { name: fr.resumes.back })).toHaveClass("backlink");
  });

  it("saves what changed, with the version it read", async () => {
    const api = await open();

    type(fr.resumes.headline, "Data analyst");
    await click(fr.resumes.save);

    expect(api.saveResume).toHaveBeenCalledWith("r-1", expect.objectContaining({ name: "Mon CV", version: 3, data: expect.objectContaining({ headline: "Data analyst" }) }));
  });

  it("says a change made elsewhere instead of overwriting it", async () => {
    await open(fakeApi({ saveResume: vi.fn(async () => Promise.reject(new ApiError(409, "version_conflict", "x"))) }));

    type(fr.resumes.headline, "Autre");
    await click(fr.resumes.save);

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.version_conflict);
  });

  it("adds an experience and splits its lines", async () => {
    const api = await open();

    await click(fr.resumes.add.experiences);
    const titles = screen.getAllByLabelText(fr.resumes.entryTitle.experiences);
    fireEvent.change(titles[1]!, { target: { value: "Alternance" } });
    fireEvent.change(screen.getAllByLabelText(fr.resumes.lines)[1]!, { target: { value: "Ligne un\nLigne deux" } });
    await click(fr.resumes.save);

    const body = vi.mocked(api.saveResume).mock.calls[0]![1] as Resume;
    expect(body.data.experiences?.[1]).toMatchObject({ title: "Alternance", lines: ["Ligne un", "Ligne deux"] });
  });

  it("saves before downloading, so the file is what is on screen", async () => {
    const api = await open();

    type(fr.resumes.headline, "Nouveau titre");
    await click(fr.resumes.pdf);

    expect(api.saveResume).toHaveBeenCalled();
    expect(api.resumeFile).toHaveBeenCalledWith("r-1", "pdf");
    expect(saved).toHaveBeenCalledWith("cv-mon-cv.pdf");
  });

  it("creates a new CV and opens it", async () => {
    const api = await open(fakeApi(), null);

    type(fr.resumes.name, "CV data");
    await click(fr.resumes.save);

    expect(api.createResume).toHaveBeenCalledWith(expect.objectContaining({ name: "CV data", language: "fr", country: "fr" }));
    expect(replace).toHaveBeenCalledWith("/fr/resumes/r-2");
  });

  it("opens an imported draft, points at what to check and keeps the contacts found only when asked", async () => {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify({
      data: { headline: "Data analyst senior" },
      contacts: { fullName: "Camille Exemple", email: "camille@example.com", phone: "", links: [] },
      checks: [{ path: "headline", words: ["senior"] }],
    }));
    const api = await open(fakeApi(), null);

    expect(screen.getByLabelText(fr.resumes.headline)).toHaveValue("Data analyst senior");
    expect(screen.getByText(/senior/, { selector: "li" })).toBeInTheDocument();
    expect(api.saveProfile).not.toHaveBeenCalled();
    await click(fr.resumes.contactsKeep);

    expect(api.saveProfile).toHaveBeenCalledWith({ fullName: "Camille Exemple", email: "camille@example.com", phone: "", city: "Tunis", links: [] });
    expect(JSON.parse(sessionStorage.getItem(DRAFT_KEY)!).contacts.email).toBe("");
  });
});
