const FALLBACK = "button[data-focus-fallback]";

const firstButton = (item: Element) => item.querySelector<HTMLElement>("button:not(:disabled)");

/** The list items around `item`: those after it, then those before it, nearest first. */
function neighbours(item: Element): Element[] {
  const items = Array.from((item.parentElement as Element).children);
  const index = items.indexOf(item);
  return [...items.slice(index + 1), ...items.slice(0, index).reverse()];
}

/**
 * For an action that removes its own button: call it before the action, and what it returns after it.
 * See docs/specs/resume-screening-prototype/ui.md section 11.3.
 */
export function nextFocus(from: Element): () => void {
  const item = from.closest("li");
  const section = from.closest("section");
  const target = item && neighbours(item).map(firstButton).find(Boolean);

  return () => {
    const focused = document.activeElement;
    if (focused !== document.body && !item?.contains(focused)) return;
    const fallback = () =>
      section?.querySelector<HTMLElement>(FALLBACK) ?? document.querySelector<HTMLElement>(FALLBACK);
    (target?.isConnected ? target : fallback())?.focus();
  };
}
