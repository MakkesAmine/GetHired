// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Letter } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { LetterNew, LetterView, type LetterApi } from "./Letters";

const push = vi.fn();
const saved = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh: vi.fn() }) }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));
vi.mock("@/lib/download", async (original) => ({
  ...(await original<typeof import("@/lib/download")>()),
  saveFile: (_blob: Blob, name: string) => saved(name),
}));

const letter: Letter = {
  id: "l-1", company: "Société Nova", title: "Analyste", language: "fr", tone: "formal", removed: 1, model: "m",
  body: "Madame, Monsieur,\n\nDirigé des rapports. Votre offre m'intéresse.\n\nCordialement.",
  checks: [{ sentence: "Dirigé des rapports.", reasons: [{ kind: "responsibility", found: "Dirigé" }] }],
  createdAt: "2026-12-16T10:00:00Z", updatedAt: "2026-12-16T10:00:00Z",
};

function fakeApi(over: Partial<LetterApi> = {}) {
  return {
    createLetter: vi.fn(async () => letter),
    getLetter: vi.fn(async () => letter),
    updateLetter: vi.fn(async (_id: string, changes: Partial<Letter>) => ({ ...letter, ...changes })),
    deleteLetter: vi.fn(async () => {}),
    letterFile: vi.fn(async () => new Blob(["x"])),
    getProfile: vi.fn(async () => ({ fullName: "Camille Exemple", email: "", phone: "", city: "Tunis", links: [] })),
    ...over,
  } as unknown as LetterApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const click = async (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await flush();
};

afterEach(() => {
  cleanup();
  push.mockClear();
  saved.mockClear();
});

describe("a new letter", () => {
  const open = (api = fakeApi()) =>
    render(<LetterNew lang="fr" cvId="c-1" offerId="o-1" dict={fr.letters} errors={fr.errors} client={api} />);

  it("is asked with the employer, the job title, the language and the tone, then opened", async () => {
    const api = fakeApi();
    open(api);

    fireEvent.change(screen.getByLabelText(fr.letters.company), { target: { value: "  Société Nova " } });
    fireEvent.change(screen.getByLabelText(fr.letters.position), { target: { value: "Analyste" } });
    fireEvent.change(screen.getByLabelText(fr.letters.tone), { target: { value: "warm" } });
    await click(fr.letters.write);

    expect(api.createLetter).toHaveBeenCalledWith({ cvId: "c-1", offerId: "o-1", company: "Société Nova", title: "Analyste", language: "fr", tone: "warm" });
    expect(push).toHaveBeenCalledWith("/fr/letters/l-1");
  });

  it("needs the employer and the job title", async () => {
    const api = fakeApi();
    open(api);

    await click(fr.letters.write);

    expect(api.createLetter).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(fr.letters.required);
  });

  it("says why it could not be written", async () => {
    open(fakeApi({ createLetter: vi.fn(async () => Promise.reject(new ApiError(429, "daily_limit", "x"))) }));

    fireEvent.change(screen.getByLabelText(fr.letters.company), { target: { value: "Nova" } });
    fireEvent.change(screen.getByLabelText(fr.letters.position), { target: { value: "Analyste" } });
    await click(fr.letters.write);

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.daily_limit);
  });
});

describe("a letter", () => {
  const open = async (api = fakeApi()) => {
    render(<LetterView lang="fr" id="l-1" dict={fr.letters} errors={fr.errors} client={api} />);
    await flush();
    return api;
  };

  it("shows what to check, what was left out, and the contact details that will be added", async () => {
    await open();

    expect(screen.getByLabelText(fr.letters.body)).toHaveValue(letter.body);
    expect(screen.getByText("Responsabilité à confirmer : « Dirigé »")).toBeInTheDocument();
    expect(screen.getByText(/1 phrase/)).toBeInTheDocument();
    expect(screen.getByText(/Camille Exemple/)).toBeInTheDocument();
  });

  it("forgets a warning whose sentence the person changed", async () => {
    await open();

    fireEvent.change(screen.getByLabelText(fr.letters.body), { target: { value: "J'ai suivi des rapports." } });

    expect(screen.queryByText("Responsabilité à confirmer : « Dirigé »")).not.toBeInTheDocument();
  });

  it("saves the corrected text, then downloads it", async () => {
    const api = await open();

    fireEvent.change(screen.getByLabelText(fr.letters.body), { target: { value: "Mon texte." } });
    await click(fr.letters.pdf);

    expect(api.updateLetter).toHaveBeenCalledWith("l-1", { body: "Mon texte." });
    expect(api.letterFile).toHaveBeenCalledWith("l-1", "pdf");
    expect(saved).toHaveBeenCalledWith("lettre-societe-nova.pdf");
  });

  it("removes it only after a confirmation", async () => {
    const api = await open();

    await click(fr.letters.remove);
    expect(api.deleteLetter).not.toHaveBeenCalled();
    await click(fr.letters.confirmRemove);

    expect(api.deleteLetter).toHaveBeenCalledWith("l-1");
    expect(push).toHaveBeenCalledWith("/fr/documents");
  });
});
