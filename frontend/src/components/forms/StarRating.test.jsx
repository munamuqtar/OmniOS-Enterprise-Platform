import { describe, it, expect, vi } from "vitest";
import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import StarRating from "./StarRating";

function Harness({ start = 0, spy = () => {} }) {
  const [v, setV] = useState(start);
  return <StarRating value={v} label="Rating" onChange={(n) => { spy(n); setV(n); }} />;
}
const group = () => screen.getByRole("radiogroup");
const star = (n) => screen.getByRole("radio", { name: `${n} star${n > 1 ? "s" : ""}` });

describe("StarRating", () => {
  it("clicking the nth star sets n, clicking the current one clears it", async () => {
    const spy = vi.fn();
    render(<Harness spy={spy} />);
    expect(group()).toHaveAccessibleName("Rating: 0 of 5 stars");
    await userEvent.click(star(3));
    expect(group()).toHaveAccessibleName("Rating: 3 of 5 stars");
    expect(star(3)).toHaveAttribute("aria-checked", "true");
    await userEvent.click(star(3));
    expect(group()).toHaveAccessibleName("Rating: 0 of 5 stars");
    await userEvent.click(star(5));
    expect(spy.mock.calls.map(([n]) => n)).toEqual([3, 0, 5]);
  });

  it("works with the keyboard: one tab stop, arrows, Home and End", async () => {
    render(<Harness start={2} />);
    await userEvent.tab();
    expect(star(2)).toHaveFocus();
    expect(star(1)).toHaveAttribute("tabindex", "-1");
    await userEvent.keyboard("{ArrowRight}");
    expect(group()).toHaveAccessibleName("Rating: 3 of 5 stars");
    expect(star(3)).toHaveFocus();
    await userEvent.keyboard("{End}");
    expect(group()).toHaveAccessibleName("Rating: 5 of 5 stars");
    await userEvent.keyboard("{ArrowRight}");                                    // stays at 5
    expect(group()).toHaveAccessibleName("Rating: 5 of 5 stars");
    await userEvent.keyboard("{ArrowLeft}{ArrowDown}");
    expect(group()).toHaveAccessibleName("Rating: 3 of 5 stars");
    await userEvent.keyboard("{Home}");
    expect(group()).toHaveAccessibleName("Rating: 0 of 5 stars");
    expect(star(1)).toHaveFocus();
    await userEvent.keyboard("{Enter}");                                         // Enter acts like a click
    expect(group()).toHaveAccessibleName("Rating: 1 of 5 stars");
  });

  it("does nothing when disabled", async () => {
    const spy = vi.fn();
    render(<StarRating value={2} onChange={spy} disabled />);
    await userEvent.click(star(4));
    expect(spy).not.toHaveBeenCalled();
  });
});
