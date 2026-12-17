// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApplicationStats } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { DashboardView, type DashboardApi } from "./DashboardView";

vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("motion/react", async (original) => ({ ...(await original<typeof import("motion/react")>()), useReducedMotion: () => true }));

const stats: ApplicationStats = {
  total: 6,
  byStatus: { to_apply: 1, sent: 1, followed_up: 1, interview: 1, offer: 1, rejected: 1, abandoned: 0 },
  funnel: { applied: 4, interview: 2, offer: 1 },
  weekly: [{ weekStart: "2026-12-07", applied: 1 }, { weekStart: "2026-12-14", applied: 3 }],
  upcoming: [{ id: "a-1", company: "Société Exemple", title: "Data analyst", nextAction: "Relancer", nextActionOn: "2026-12-10", status: "sent" }],
  averageMatch: 68,
};

const api = (value: ApplicationStats | Error = stats) =>
  ({ getStats: vi.fn(async () => (value instanceof Error ? Promise.reject(value) : value)) }) as unknown as DashboardApi;

const open = async (client = api()) => {
  render(<DashboardView lang="fr" dict={fr.dashboard} applications={fr.applications} errors={fr.errors} client={client} today="2026-12-15" />);
  await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
};

afterEach(cleanup);

describe("the dashboard", () => {
  it("shows the numbers, the share of each step and the average match", async () => {
    await open();

    expect(screen.getByTestId("total")).toHaveTextContent("6");
    expect(screen.getByTestId("applied")).toHaveTextContent("4");
    expect(screen.getByText("50 % des envois")).toBeInTheDocument();
    expect(screen.getByText("25 % des envois")).toBeInTheDocument();
    expect(screen.getByText("68")).toBeInTheDocument();
  });

  it("draws one bar per week, each with its words for screen readers", async () => {
    await open();

    expect(screen.getByRole("img", { name: fr.dashboard.weeklyTitle })).toBeInTheDocument();
    expect(screen.getAllByTestId("week")).toHaveLength(2);
    expect(screen.getAllByTestId("week")[1]).toHaveTextContent("3");
  });

  it("lists what is to do, overdue marked, with the way to the application", async () => {
    await open();

    expect(screen.getByRole("link", { name: /Société Exemple/ })).toHaveAttribute("href", "/fr/applications/a-1");
    expect(screen.getByText(fr.applications.overdue)).toBeInTheDocument();
  });

  it("says how it fills when there is nothing yet", async () => {
    await open(api({ ...stats, total: 0 }));

    expect(screen.getByText(fr.dashboard.empty)).toBeInTheDocument();
  });

  it("says what went wrong", async () => {
    await open(api(new ApiError(502, "upstream_unavailable", "x")));

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.upstream_unavailable);
  });
});
