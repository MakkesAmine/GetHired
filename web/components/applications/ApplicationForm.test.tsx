// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Application } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { ApplicationDetail, ApplicationNew, type DetailApi } from "./ApplicationForm";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: push, refresh: vi.fn() }) }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));

const application: Application = {
  id: "a-1", company: "Société Exemple", title: "Data analyst", location: "Tunis", url: "https://jobs.example.com/1",
  status: "sent", appliedOn: "2026-12-10", nextAction: "Relancer", nextActionOn: "2026-12-20", notes: "", offerText: "Offre",
  match: { id: "m-1", cvId: "c-1" }, matchScore: 71, createdAt: "2026-12-10T10:00:00Z", updatedAt: "2026-12-10T10:00:00Z",
  events: [
    { fromStatus: null, toStatus: "to_apply", at: "2026-12-09T10:00:00Z" },
    { fromStatus: "to_apply", toStatus: "sent", at: "2026-12-10T10:00:00Z" },
  ],
};

function fakeApi(over: Partial<DetailApi> = {}) {
  return {
    createApplication: vi.fn(async () => ({ ...application, id: "new-1" })),
    getApplication: vi.fn(async () => application),
    updateApplication: vi.fn(async () => application),
    deleteApplication: vi.fn(async () => {}),
    ...over,
  } as unknown as DetailApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const submit = async (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await flush();
};

afterEach(() => {
  cleanup();
  push.mockClear();
});

describe("a new application", () => {
  it("is created from what was typed, with the comparison it came from, and opened", async () => {
    const api = fakeApi();
    render(<ApplicationNew lang="fr" dict={fr.applications} errors={fr.errors} matchId="m-1" client={api} />);

    type(fr.applications.company, "  Autre SARL ");
    type(fr.applications.position, "Data engineer");
    type(fr.applications.nextActionOn, "2026-12-22");
    await submit(fr.applications.create);

    expect(api.createApplication).toHaveBeenCalledWith({
      company: "Autre SARL", title: "Data engineer", location: "", url: "", status: "to_apply", nextAction: "",
      nextActionOn: "2026-12-22", notes: "", offerText: "", matchId: "m-1",
    });
    expect(push).toHaveBeenCalledWith("/fr/applications/new-1");
    expect(screen.queryByText(fr.applications.fromMatch)).toBeInTheDocument();
  });

  it("needs a company and a position", async () => {
    const api = fakeApi();
    render(<ApplicationNew lang="fr" dict={fr.applications} errors={fr.errors} client={api} />);

    type(fr.applications.company, "   ");
    await submit(fr.applications.create);

    expect(api.createApplication).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(fr.applications.required);
  });
});

describe("an application", () => {
  async function open(api = fakeApi()) {
    render(<ApplicationDetail lang="fr" id="a-1" dict={fr.applications} errors={fr.errors} client={api} />);
    await flush();
    return api;
  }

  it("shows what was saved, its history and the comparison it came from", async () => {
    await open();

    expect(screen.getByLabelText(fr.applications.company)).toHaveValue("Société Exemple");
    expect(screen.getByRole("link", { name: fr.applications.seeMatch })).toHaveAttribute("href", "/fr/cv/c-1/match/m-1");
    expect(screen.getByText("À postuler → Envoyée")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: fr.applications.openLink })).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("sends only what was changed", async () => {
    const api = await open();

    type(fr.applications.notes, "appeler lundi");
    type(fr.applications.nextActionOn, "");
    await submit(fr.applications.save);

    expect(api.updateApplication).toHaveBeenCalledWith("a-1", { notes: "appeler lundi", nextActionOn: null });
  });

  it("keeps what was typed when the save fails, and says why", async () => {
    await open(fakeApi({ updateApplication: vi.fn(async () => Promise.reject(new ApiError(502, "upstream_unavailable", "x"))) }));

    type(fr.applications.notes, "important");
    await submit(fr.applications.save);

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.upstream_unavailable);
    expect(screen.getByLabelText(fr.applications.notes)).toHaveValue("important");
  });

  it("removes it only after a confirmation", async () => {
    const api = await open();

    await submit(fr.applications.remove);
    expect(api.deleteApplication).not.toHaveBeenCalled();
    await submit(fr.applications.confirmRemove);

    expect(api.deleteApplication).toHaveBeenCalledWith("a-1");
    expect(push).toHaveBeenCalledWith("/fr/applications");
  });

  it("says an application that no longer exists", async () => {
    await open(fakeApi({ getApplication: vi.fn(async () => Promise.reject(new ApiError(404, "application_not_found", "x"))) }));

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.application_not_found);
  });
});
