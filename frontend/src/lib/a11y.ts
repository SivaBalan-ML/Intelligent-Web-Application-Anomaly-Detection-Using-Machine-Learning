import type { KeyboardEvent } from "react";

/**
 * Spread onto a <tr> that navigates on click, so it's also reachable and
 * activatable from the keyboard (Tab + Enter/Space) and announced as a
 * button rather than silently swallowed by screen readers.
 */
export function clickableRowProps(onActivate: () => void, label: string) {
  return {
    role: "button" as const,
    tabIndex: 0,
    "aria-label": label,
    onClick: onActivate,
    onKeyDown: (e: KeyboardEvent<HTMLTableRowElement>) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}
