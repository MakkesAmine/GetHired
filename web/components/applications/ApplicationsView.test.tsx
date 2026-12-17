// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApplicationSummary } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { ApplicationsView, type ApplicationsApi } from "./ApplicationsView";

vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));

const one = (id: string, more: Partial<ApplicationSummary> = {}): ApplicationSummary => ({
  id, company: "Société Exemple", title: "Data analyst", location: "Tunis", url: "", status: "to_apply", appliedOn: null,
  nextAction: "", nextActionOn: null, match: null, matchScore: null, createdAt: "2026-12-15T10:00:00Z",
  updatedAt: "2026-12-15T10:00:00Z", ...more,
});

function fakeApi(items: ApplicationSummary[], over: Partial<ApplicationsApi> = {}) {
  return {
    listApplications: vi.fn(async () => ({ items })),
    updateApplication: vi.fn(async () => ({})),
    ...over,
  } as unknown as ApplicationsApi;
}

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));

async function open(api: ApplicationsApi) {
  render(<ApplicationsView lang="fr" dict={fr.applications} errors={fr.errors} client={api} today="2026-12-15" />);
  await flush();
}

beforeEach(() => localStorage.clear());
afterEach(cleanup);

describe("my applications", () => {
  it("lists them with their company, position and status", async () => {
    await open(fakeApi([one("a"), one("b", { company: "Autre SARL", status: "interview", matchScore: 72 })]));

    const table = screen.getByRole("table");
    expect(within(table).getByRole("link", { name: /Autre SARL/ })).toHaveAttribute("href", "/fr/applications/b");
    expect(within(table).getByText("72")).toBeInTheDocument();
  });

  it("says how to start when there is none", async () => {
    await open(fakeApi([]));

    expect(screen.getByText(fr.applications.empty)).toBeInTheDocument();
  });

  it("keeps only what matches the search", async () => {
    await open(fakeApi([one("a"), one("b", { company: "Autre SARL" })]));

    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "autre" } });

    expect(screen.queryByRole("link", { name: /Société Exemple/ })).toBeNull();
    expect(screen.getByRole("link", { name: /Autre SARL/ })).toBeInTheDocument();
  });

  it("changes a status from the list, and tells the API", async () => {
    const api = fakeApi([one("a")]);
    await open(api);

    fireEvent.change(screen.getByRole("combobox", { name: /Déplacer Société Exemple/ }), { target: { value: "sent" } });
    await flush();

    expect(api.updateApplication).toHaveBeenCalledWith("a", { status: "sent" });
    expect(screen.getByRole("combobox", { name: /Déplacer Société Exemple/ })).toHaveValue("sent");
  });

  it("puts the status back, and says why, when the change is refused", async () => {
    const api = fakeApi([one("a")], { updateApplication: vi.fn(async () => Promise.reject(new ApiError(502, "upstream_unavailable", "x"))) });
    await open(api);

    fireEvent.change(screen.getByRole("combobox", { name: /Déplacer Société Exemple/ }), { target: { value: "sent" } });
    await flush();

    expect(screen.getByRole("combobox", { name: /Déplacer Société Exemple/ })).toHaveValue("to_apply");
    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.upstream_unavailable);
  });

  it("shows the columns by status, and remembers that view", async () => {
    await open(fakeApi([one("a", { status: "interview" })]));

    fireEvent.click(screen.getByRole("button", { name: fr.applications.board }));

    const column = screen.getByRole("region", { name: new RegExp(fr.applications.statuses.interview) });
    expect(within(column).getByText("Société Exemple")).toBeInTheDocument();
    expect(localStorage.getItem("gethired:v1:applications-view")).toBe("board");
  });

  it("marks what is overdue", async () => {
    await open(fakeApi([one("a", { status: "sent", nextAction: "Relancer", nextActionOn: "2026-12-10" })]));

    expect(screen.getByText(fr.applications.overdue)).toBeInTheDocument();
  });

  it("says it could not load, and offers to try again", async () => {
    const list = vi.fn().mockRejectedValueOnce(new ApiError(500, "internal_error", "x", "r-1")).mockResolvedValue({ items: [] });
    await open(fakeApi([], { listApplications: list }));

    fireEvent.click(screen.getByRole("button", { name: fr.applications.retry }));
    await flush();

    expect(list).toHaveBeenCalledTimes(2);
    expect(screen.getByText(fr.applications.empty)).toBeInTheDocument();
  });
});
