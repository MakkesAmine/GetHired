// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import fr from "@/messages/fr";

import { AccountView } from "./AccountView";

// What was asked of the API and of the accounts, in order: the order is what matters here.
const { calls, note } = vi.hoisted(() => {
  const calls: string[] = [];
  return { calls, note: (name: string) => async () => void calls.push(name) };
});

vi.mock("@/lib/api/browser", () => ({
  api: {
    getMe: async () => ({ data: { cvs: 1, offers: 1, matches: 1 }, durable: { applications: 2, profiles: 1, resumes: 1, letters: 0 }, expiresAt: null }),
    eraseMyData: note("eraseMyData"),
    eraseEverything: note("eraseEverything"),
  },
}));
// The same object at each render, as the real hook gives: a new one would read the account again and again.
const SESSION = { isPending: false, data: { user: { email: "test@example.com", isAnonymous: false } } };
vi.mock("@/lib/auth/client", () => ({
  authClient: {
    useSession: () => SESSION,
    deleteUser: async () => {
      calls.push("deleteUser");
      return { error: null };
    },
    signOut: async () => {},
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));
vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));
vi.mock("@/components/Toasts", () => ({ useToast: () => vi.fn() }));
vi.mock("./ProfileForm", () => ({ ProfileForm: () => <h2>coordonnées</h2> }));

const flush = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 0))));
const click = async (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await flush();
};
const open = async () => {
  render(<AccountView lang="fr" dict={fr.account} auth={fr.auth} errors={fr.errors} />);
  await flush();
};

afterEach(() => {
  cleanup();
  calls.length = 0;
});

describe("the account page", () => {
  it("shows the address used to sign in on its own, then the contact details before the rest", async () => {
    await open();

    expect(screen.getByText("test@example.com")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })[0]).toHaveTextContent("coordonnées");
  });
});

describe("the two ways out of the account page", () => {
  it("erasing the analyses leaves the applications and the contact details", async () => {
    await open();
    await click(fr.account.eraseButton);

    expect(calls).toEqual(["eraseMyData"]);
  });

  it("deleting the account erases everything that is kept, then the account", async () => {
    await open();
    await click(fr.account.deleteButton);
    fireEvent.change(screen.getByLabelText(fr.account.deletePassword), { target: { value: "throwaway" } });
    await click(fr.account.deleteConfirm);

    expect(calls).toEqual(["eraseEverything", "deleteUser"]);
  });
});
