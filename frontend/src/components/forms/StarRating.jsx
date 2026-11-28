import { useRef } from "react";
import { Star } from "lucide-react";

const STARS = [1, 2, 3, 4, 5];

/**
 * 0 to 5 stars. Clicking the nth star sets n; clicking the current rating again clears it to 0.
 * Keyboard: a radio group with one tab stop; arrows change the rating by one, Home clears, End sets 5,
 * Enter or Space on a star acts like a click.
 */
export default function StarRating({ value = 0, onChange, label = "Rating", disabled = false, size = 16 }) {
  const refs = useRef([]);
  const focusStar = (n) => refs.current[Math.max(n, 1) - 1]?.focus();
  const choose = (n) => { if (!disabled) onChange(n === value ? 0 : n); };

  function onKeyDown(e) {
    const moves = { ArrowRight: value + 1, ArrowUp: value + 1, ArrowLeft: value - 1, ArrowDown: value - 1, Home: 0, End: 5 };
    if (!(e.key in moves)) return;
    e.preventDefault();
    e.stopPropagation();
    const next = Math.min(5, Math.max(0, moves[e.key]));
    if (!disabled && next !== value) onChange(next);
    focusStar(next);
  }

  return (
    <div className={`stars ${disabled ? "disabled" : ""}`} role="radiogroup" onKeyDown={onKeyDown}
         aria-label={`${label}: ${value} of 5 stars`} aria-disabled={disabled || undefined}>
      {STARS.map((n) => (
        <button key={n} ref={(el) => { refs.current[n - 1] = el; }} type="button" role="radio"
                aria-checked={n === value} aria-label={`${n} star${n > 1 ? "s" : ""}`}
                tabIndex={n === Math.max(value, 1) ? 0 : -1} className={`star ${n <= value ? "on" : ""}`}
                disabled={disabled} draggable={false} onClick={(e) => { e.stopPropagation(); choose(n); }}>
          <Star size={size} aria-hidden="true" fill={n <= value ? "currentColor" : "none"} />
        </button>
      ))}
    </div>
  );
}
