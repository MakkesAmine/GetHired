// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Adaptation } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { emptyDraft, type Draft } from "@/lib/resume";
import fr from "@/messages/fr";

import { AdaptPanel, type AdaptApi } from "./AdaptPanel";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));

const result: Adaptation = {
  changes: [
    { kind: "summary", status: "verified", before: "Étudiant.", after: "Analyste à l'aise avec Python.", section: "", reasons: [], groups: [] },
    { kind: "line", status: "to_check", before: "rapports de vente", after: "Produit des rapports de vente", section: "experiences", reasons: [{ kind: "creation", found: "Produit" }], groups: [] },
    { kind: "skills", status: "verified", before: "", after: "", section: "", reasons: [], groups: [{ name: "Outils", items: ["Python", "Excel"] }] },
  ],
  missing: ["Kubernetes"],
  refused: 1,
};

function fakeApi(over: Partial<AdaptApi> = {}) {
  return {
    adaptResume: vi.fn(async () => result),
    matchResume: vi.fn(async () => ({ score: 52, missing: ["Kubernetes"] })),
    createResume: vi.fn(async (body: { name: string }) => ({ id: "r-9", name: body.name })),
    ...over,
  } as unknown as AdaptApi;
}

const start: Draft = {
  ...emptyDraft(),
  summary: "Étudiant.",
  experiences: [{ title: "Stage", organisation: "", city: "", start: "", end: "", lines: "rapports de vente\nautre ligne" }],
  skills: [{ name: "Outils", items: "Excel, Python" }],
};

let current: Draft = start;
function Harness({ api }: { api: AdaptApi }) {
  const [draft, setDraft] = useState(start);
  return (
    <AdaptPanel lang="fr" dict={fr.resumes.adapt} reasons={fr.letters.reasons} errors={fr.errors} client={api} name="Mon CV" language="fr"
      country="fr" draft={draft} onDraft={(update) => setDraft((d) => (current = update(d)))} />
  );
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const click = async (element: HTMLElement) => {
  fireEvent.click(element);
  await flush();
};
const propose = async (api = fakeApi()) => {
  render(<Harness api={api} />);
  await click(screen.getByRole("button", { name: fr.resumes.adapt.open }));
  fireEvent.change(screen.getByLabelText(fr.resumes.adapt.offer), { target: { value: "Nova cherche un analyste Python et Kubernetes." } });
  fireEvent.change(screen.getByLabelText(fr.resumes.adapt.company), { target: { value: "Nova" } });
  await click(screen.getByRole("button", { name: fr.resumes.adapt.propose }));
  await flush(); // the score is asked once the proposals are there
  return api;
};

afterEach(() => {
  cleanup();
  push.mockClear();
  sessionStorage.clear();
  current = start;
});

describe("adapting a CV to an offer", () => {
  it("is one button on the editor; the offer form opens in a window, not at the bottom of the page", async () => {
    const { container } = render(<Harness api={fakeApi()} />);
    const dialog = container.querySelector("dialog")!;
    expect(dialog).not.toHaveAttribute("open");

    await click(screen.getByRole("button", { name: fr.resumes.adapt.open }));

    expect(dialog).toHaveAttribute("open");
    expect(dialog).toContainElement(screen.getByLabelText(fr.resumes.adapt.offer));
  });

  it("closes with its own button, and keeps what was typed and proposed when it is opened again", async () => {
    const { container } = render(<Harness api={fakeApi()} />);
    const dialog = container.querySelector("dialog")!;
    await click(screen.getByRole("button", { name: fr.resumes.adapt.open }));
    fireEvent.change(screen.getByLabelText(fr.resumes.adapt.offer), { target: { value: "Nova cherche un analyste Python et Kubernetes." } });

    await click(screen.getByRole("button", { name: fr.resumes.adapt.close }));
    expect(dialog).not.toHaveAttribute("open");
    await click(screen.getByRole("button", { name: fr.resumes.adapt.open }));

    expect(screen.getByLabelText(fr.resumes.adapt.offer)).toHaveValue("Nova cherche un analyste Python et Kubernetes.");
  });

  it("proposes changes, lists what is missing and gives the match score", async () => {
    const api = await propose();

    expect(api.adaptResume).toHaveBeenCalledWith(expect.objectContaining({ summary: "Étudiant." }), "fr",
      { offerText: "Nova cherche un analyste Python et Kubernetes.", company: "Nova", title: "" });
    expect(screen.getByText("Produit des rapports de vente")).toBeInTheDocument();
    expect(screen.getByText("Kubernetes")).toBeInTheDocument();
    expect(screen.getByText("Correspondance avec l'offre : 52 / 100")).toBeInTheDocument();
    expect(screen.getByText(/1 proposition/)).toBeInTheDocument();
  });

  it("changes the draft only for what is accepted, and undoes it", async () => {
    await propose();

    await click(screen.getAllByRole("button", { name: fr.resumes.adapt.accept })[1]!);
    expect(current.experiences[0]!.lines).toBe("Produit des rapports de vente\nautre ligne");
    expect(current.summary).toBe("Étudiant.");

    await click(screen.getByRole("button", { name: fr.resumes.adapt.undo }));
    expect(current.experiences[0]!.lines).toBe("rapports de vente\nautre ligne");
  });

  it("reorders the skills without adding any", async () => {
    await propose();

    await click(screen.getAllByRole("button", { name: fr.resumes.adapt.accept })[2]!);

    expect(current.skills).toEqual([{ name: "Outils", items: "Python, Excel" }]);
  });

  it("saves the adapted version as a new CV, the original staying", async () => {
    const api = await propose();
    await click(screen.getAllByRole("button", { name: fr.resumes.adapt.accept })[0]!);

    await click(screen.getByRole("button", { name: "Enregistrer comme nouveau CV pour Nova" }));

    expect(api.createResume).toHaveBeenCalledWith(expect.objectContaining({ name: "Mon CV — Nova", data: expect.objectContaining({ summary: "Analyste à l'aise avec Python." }) }));
    expect(push).toHaveBeenCalledWith("/fr/resumes/r-9");
  });

  it("says why it could not be done", async () => {
    await propose(fakeApi({ adaptResume: vi.fn(async () => Promise.reject(new ApiError(429, "daily_limit", "x"))) }));

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.daily_limit);
  });
});
