import { beforeEach, describe, expect, it } from "vitest";
import { nextFocus } from "./next-focus";

const element = (id: string) => document.getElementById(id) as HTMLElement;

/** Runs `act` as an action started from `id`, whose focus the browser has when it begins. */
function actOn(id: string, act: () => void) {
  element(id).focus();
  const focusNext = nextFocus(element(id));
  act();
  focusNext();
  return document.activeElement?.id;
}

describe("nextFocus", () => {
  beforeEach(() => {
    document.body.innerHTML = `
      <button id="page" data-focus-fallback></button>
      <section>
        <ul>
          <li id="one"><button id="a1"></button></li>
          <li id="two"><button id="b1"></button><button id="b2"></button></li>
          <li id="line">Not evaluated</li>
          <li id="three"><button id="c1" disabled></button><button id="c2"></button></li>
        </ul>
        <button id="own" data-focus-fallback></button>
      </section>
      <section><ul><li id="alone"><button id="d1"></button></li></ul></section>
      <button id="outside"></button>`;
  });

  it.each([
    ["the next item, past one without a button and a disabled button", "b2", "two", "c2"],
    ["the previous item after the last one", "c2", "three", "b1"],
    ["the button of the page for the only item", "d1", "alone", "page"],
    ["the button of the page for something outside a list", "outside", "outside", "page"],
  ])("goes to %s", (_case, from, removed, next) => {
    expect(actOn(from, () => element(removed).remove())).toBe(next);
  });

  it("goes to the button of the section when no item is left", () => {
    expect(actOn("b1", () => document.querySelector("ul")?.replaceChildren())).toBe("own");
  });

  it("goes on when the item stays without its button", () => {
    expect(actOn("a1", () => {})).toBe("b1");
  });

  it("leaves the focus where the user went", () => {
    const act = () => {
      element("one").remove();
      element("outside").focus();
    };

    expect(actOn("a1", act)).toBe("outside");
  });

  it("does nothing when there is nowhere to go", () => {
    const act = () => {
      document.body.innerHTML = "";
    };

    expect(actOn("a1", act)).toBe("");
  });
});
