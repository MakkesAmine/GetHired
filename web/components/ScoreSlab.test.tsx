// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ScoreSlab } from "./ScoreSlab";

afterEach(cleanup);

const slab = () => <ScoreSlab score={68} state="done" title="Note" stateLabel="analysé" outOf="sur 100" />;

describe("the scoreboard", () => {
  it("paints its ring with a gradient that exists (a stroke that points nowhere is invisible)", () => {
    const { container } = render(slab());

    const stroke = container.querySelector("circle.val")!.getAttribute("stroke")!;
    const id = /^url\(#(.+)\)/.exec(stroke)![1]!;
    expect(container.querySelector(`linearGradient[id="${id}"]`)).not.toBeNull();
  });

  it("gives each scoreboard of a page its own gradient", () => {
    const { container } = render(
      <>
        {slab()}
        {slab()}
      </>,
    );

    const ids = [...container.querySelectorAll("linearGradient")].map((node) => node.id);
    expect(new Set(ids).size).toBe(2);
  });
});
