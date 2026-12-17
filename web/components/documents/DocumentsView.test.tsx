// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DRAFT_KEY } from "@/components/resumes/ResumeEditor";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { DocumentsView, type DocumentsApi } from "./DocumentsView";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
let lastCv: string | null = null;
vi.mock("@/lib/useLastCv", () => ({ useLastCv: () => lastCv }));

const draft = { data: { headline: "x" }, contacts: { fullName: "", email: "", phone: "", links: [] }, checks: [] };

function fakeApi(over: Partial<DocumentsApi> = {}) {
  return {
    listLetters: vi.fn(async () => ({ items: [{ id: "l-1", company: "Nova", title: "Analyste", language: "fr", updatedAt: "2026-12-16T10:00:00Z" }] })),
    listResumes: vi.fn(async () => ({ items: [{ id: "r-1", name: "CV data", language: "fr", country: "fr", updatedAt: "2026-12-16T10:00:00Z" }] })),
    importResume: vi.fn(async () => draft),
    resumeFromCv: vi.fn(async () => draft),
    ...over,
  } as unknown as DocumentsApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const open = async (api = fakeApi()) => {
  const view = render(<DocumentsView lang="fr" dict={fr.documents} errors={fr.errors} client={api} />);
  await flush();
  return { api, view };
};

afterEach(() => {
  cleanup();
  push.mockClear();
  sessionStorage.clear();
  lastCv = null;
});

describe("my documents", () => {
  it("lists the CVs and the letters, each leading to it", async () => {
    await open();

    expect(screen.getByRole("link", { name: /CV data/ })).toHaveAttribute("href", "/fr/resumes/r-1");
    expect(screen.getByRole("link", { name: /Nova/ })).toHaveAttribute("href", "/fr/letters/l-1");
    expect(screen.getByRole("link", { name: fr.documents.newResume })).toHaveAttribute("href", "/fr/resumes/new");
    expect(screen.queryByRole("button", { name: fr.documents.fromLast })).not.toBeInTheDocument();
  });

  it("imports a file into a draft kept for the editor", async () => {
    const { api, view } = await open();
    const file = new File(["x"], "cv.docx");

    fireEvent.change(view.container.querySelector("input[type=file]")!, { target: { files: [file] } });
    await flush();

    expect(api.importResume).toHaveBeenCalledWith(file, "fr");
    expect(JSON.parse(sessionStorage.getItem(DRAFT_KEY)!)).toEqual(draft);
    expect(push).toHaveBeenCalledWith("/fr/resumes/new");
  });

  it("starts from the last analysed CV when this browser has one", async () => {
    lastCv = "c-1";
    const { api } = await open();

    fireEvent.click(screen.getByRole("button", { name: fr.documents.fromLast }));
    await flush();

    expect(api.resumeFromCv).toHaveBeenCalledWith("c-1");
    expect(push).toHaveBeenCalledWith("/fr/resumes/new");
  });

  it("says why a file could not be read", async () => {
    const { view } = await open(fakeApi({ importResume: vi.fn(async () => Promise.reject(new ApiError(422, "scanned_file", "x"))) }));

    fireEvent.change(view.container.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "cv.pdf")] } });
    await flush();

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.scanned_file);
  });
});
