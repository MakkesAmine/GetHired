// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccountOnly } from "./AccountOnly";

const session = vi.fn();
vi.mock("@/lib/auth/client", () => ({ authClient: { useSession: () => session() } }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));

const open = () =>
  render(
    <AccountOnly lang="fr" next="/fr/dashboard" text="Compte requis" signUp="Créer un compte" signIn="Se connecter">
      <p>privé</p>
    </AccountOnly>,
  );

afterEach(cleanup);

describe("what is for accounts only", () => {
  it("shows its content to an account", () => {
    session.mockReturnValue({ isPending: false, data: { user: { isAnonymous: false } } });
    open();

    expect(screen.getByText("privé")).toBeInTheDocument();
  });

  it.each([
    ["nobody", null],
    ["a guest", { user: { isAnonymous: true } }],
  ])("asks %s to create an account, and to come back afterwards", (_who, data) => {
    session.mockReturnValue({ isPending: false, data });
    open();

    expect(screen.queryByText("privé")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Créer un compte" })).toHaveAttribute("href", "/fr/signup?next=%2Ffr%2Fdashboard");
    expect(screen.getByRole("link", { name: "Se connecter" })).toHaveAttribute("href", "/fr/signin?next=%2Ffr%2Fdashboard");
  });

  it("shows neither while the session is being read", () => {
    session.mockReturnValue({ isPending: true, data: null });
    open();

    expect(screen.queryByText("privé")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
