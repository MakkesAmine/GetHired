// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DeleteButton } from "./DeleteButton";

afterEach(cleanup);

const open = (onConfirm = vi.fn()) => {
  render(<DeleteButton label="Supprimer ce CV" confirmLabel="Confirmer la suppression" cancelLabel="Annuler" onConfirm={onConfirm} />);
  return onConfirm;
};
const click = async (name: string) => {
  await act(async () => void fireEvent.click(screen.getByRole("button", { name })));
};

describe("a deletion that cannot be undone", () => {
  it("is a button that says so, and does nothing at the first click", async () => {
    const onConfirm = open();

    expect(screen.getByRole("button", { name: "Supprimer ce CV" })).toHaveClass("btn", "danger");
    await click("Supprimer ce CV");

    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("is done by the confirmation, once", async () => {
    const onConfirm = open(vi.fn(() => new Promise<void>(() => {})));

    await click("Supprimer ce CV");
    await click("Confirmer la suppression");
    await click("Confirmer la suppression");

    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("can be given up", async () => {
    const onConfirm = open();

    await click("Supprimer ce CV");
    await click("Annuler");

    expect(screen.queryByRole("button", { name: "Confirmer la suppression" })).toBeNull();
    expect(screen.getByRole("button", { name: "Supprimer ce CV" })).toBeInTheDocument();
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
