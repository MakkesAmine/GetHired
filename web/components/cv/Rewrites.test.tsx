// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Rewrites as Kept, RewriteLine } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { Rewrites, type RewritesApi } from "./Rewrites";

vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));

const line = (over: Partial<RewriteLine>): RewriteLine => ({
  line: "rapports de vente", problems: ["no_action_verb"], suggestion: "Produit des rapports de vente", status: "verified",
  reasons: [], choice: null, text: null, ...over,
});

const kept = (...lines: RewriteLine[]): Kept => ({ id: "r-1", cvId: "cv-1", model: "m", lines, createdAt: "2026-12-16T10:00:00Z" });

const three = kept(
  line({}),
  line({ line: "gestion du parc", status: "to_check", suggestion: "Dirigé la gestion du parc", reasons: [{ kind: "responsibility", found: "Dirigé" }] }),
  line({ line: "suivi des serveurs", status: "refused", suggestion: null, reasons: [{ kind: "number", found: "40 %" }] }),
);
const translated = kept(line({ status: "refused", suggestion: null, reasons: [{ kind: "language", found: "French" }] }));

function fakeApi(over: Partial<RewritesApi> = {}) {
  return {
    getRewrites: vi.fn(async () => null),
    proposeRewrites: vi.fn(async () => three),
    chooseLine: vi.fn(async (_id: string, index: number, choice: "accepted" | "rejected" | null, text?: string) => ({
      ...three,
      lines: three.lines.map((item, i) => (i === index ? { ...item, choice, text: text ?? null } : item)),
    })),
    removeRewrites: vi.fn(async () => {}),
    ...over,
  } as unknown as RewritesApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const click = async (element: HTMLElement) => {
  fireEvent.click(element);
  await flush();
};
const open = async (client: RewritesApi) => {
  render(<Rewrites cvId="cv-1" dict={fr.rewrite} errors={fr.errors} client={client} />);
  await flush();
};

afterEach(cleanup);

describe("the rewrites of the weak lines", () => {
  it("are asked for, then shown line by line with what the check found", async () => {
    const api = fakeApi();
    await open(api);

    await click(screen.getByRole("button", { name: fr.rewrite.button }));

    expect(api.proposeRewrites).toHaveBeenCalledWith("cv-1");
    expect(screen.getByText("Produit des rapports de vente")).toBeInTheDocument();
    expect(screen.getByText(fr.rewrite.verified)).toBeInTheDocument();
    expect(screen.getByText("Responsabilité à confirmer : « Dirigé »")).toBeInTheDocument();
    expect(screen.getByText("Proposition écartée : elle ajoutait « 40 % »")).toBeInTheDocument();
  });

  it("says a proposal in another language was dropped", async () => {
    await open(fakeApi({ getRewrites: vi.fn(async () => translated) }));

    expect(screen.getByText(fr.rewrite.wrongLanguage)).toBeInTheDocument();
  });

  it("shows what was already asked without asking again", async () => {
    const api = fakeApi({ getRewrites: vi.fn(async () => three) });
    await open(api);

    expect(screen.getByText("Produit des rapports de vente")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: fr.rewrite.button })).not.toBeInTheDocument();
  });

  it("keeps the person's choice", async () => {
    const api = fakeApi({ getRewrites: vi.fn(async () => three) });
    await open(api);

    await click(screen.getAllByRole("button", { name: fr.rewrite.accept })[0]!);

    expect(api.chooseLine).toHaveBeenCalledWith("r-1", 0, "accepted", undefined);
    expect(screen.getByText(fr.rewrite.accepted)).toBeInTheDocument();
  });

  it("asks to fill a hole before accepting it", async () => {
    const hole = kept(line({ suggestion: "Produit [chiffre ?] rapports" }));
    const api = fakeApi({ getRewrites: vi.fn(async () => hole), chooseLine: vi.fn(async () => hole) });
    await open(api);

    await click(screen.getByRole("button", { name: fr.rewrite.accept }));
    expect(api.chooseLine).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(fr.rewrite.hole);
    await click(screen.getByRole("button", { name: fr.rewrite.save }));
    expect(api.chooseLine).not.toHaveBeenCalled();

    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Produit 4 rapports" } });
    await click(screen.getByRole("button", { name: fr.rewrite.save }));

    expect(api.chooseLine).toHaveBeenCalledWith("r-1", 0, "accepted", "Produit 4 rapports");
  });

  it("copies the accepted sentences, in the person's words when they changed them", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const accepted = kept(line({ choice: "accepted" }), line({ choice: "accepted", text: "Mes mots" }), line({ choice: "rejected" }));
    await open(fakeApi({ getRewrites: vi.fn(async () => accepted) }));

    await click(screen.getByRole("button", { name: fr.rewrite.copy }));

    expect(writeText).toHaveBeenCalledWith("Produit des rapports de vente\nMes mots");
  });

  it("says why it could not be done, and lets try again", async () => {
    await open(fakeApi({ proposeRewrites: vi.fn(async () => Promise.reject(new ApiError(429, "daily_limit", "x"))) }));

    await click(screen.getByRole("button", { name: fr.rewrite.button }));

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.daily_limit);
    expect(screen.getByRole("button", { name: fr.rewrite.button })).toBeEnabled();
  });
});
