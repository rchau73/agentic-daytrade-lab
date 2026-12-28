// A button that shows a panel under it (#347): the status strip's chips, "Layers ▾" and
// "Manual ▾". A disclosure, not a modal: a real <button> with aria-expanded and aria-controls,
// Escape closes it and gives the focus back to the button, a click outside closes it. The panel
// stays mounted while closed (hidden), so what it holds keeps its state and its keys (the manual
// toolbar's Esc disarms, its armed order) whether it shows or not. The panel stacks above the
// charts' own layers (`PANEL_Z`): lightweight-charts puts a 9 px pane-separator handle at
// z-index 50, which took the clicks of a tall panel's controls over it (PRD E9's Take over).
import { useEffect, useId, useRef, type ReactNode } from "react";

/** Above lightweight-charts' pane-separator handle (z-index 50) and its resize cover (49). */
export const PANEL_Z = 60;

export function Popover({
  open,
  onOpen,
  onClose,
  button,
  buttonClass,
  buttonLabel,
  buttonTitle,
  testId,
  panelLabel,
  align = "left",
  width = "w-[360px]",
  disabled = false,
  children,
}: {
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  /** What the button shows. */
  button: ReactNode;
  buttonClass: string;
  /** The button's accessible name, when its text is not enough ("Day P&L −0.00610 BTC, 21 % of target"). */
  buttonLabel?: string;
  buttonTitle?: string;
  /** The button's test id; the panel's is `${testId}-panel`. */
  testId: string;
  /** The panel's accessible name. */
  panelLabel: string;
  /** Which edge of the button the panel lines up with (right for the chips at the end of a row). */
  align?: "left" | "right";
  width?: string;
  disabled?: boolean;
  children: ReactNode;
}) {
  const id = useId();
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      onClose();
      trigger.current?.focus();
    };
    const onDown = (event: PointerEvent) => {
      if (wrap.current && event.target instanceof Node && !wrap.current.contains(event.target)) onClose();
    };
    window.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
    };
  }, [open, onClose]);
  return (
    <div ref={wrap} className="relative min-w-0">
      <button
        ref={trigger}
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-label={buttonLabel}
        title={buttonTitle}
        disabled={disabled}
        onClick={() => (open ? onClose() : onOpen())}
        className={buttonClass}
        data-testid={testId}
      >
        {button}
      </button>
      <div
        id={id}
        role="group"
        style={{ zIndex: PANEL_Z }}
        aria-label={panelLabel}
        hidden={!open}
        className={`absolute top-full mt-1 max-h-[min(80vh,720px)] max-w-[calc(100vw-16px)] overflow-auto rounded-[var(--radius-card)] border border-line bg-surface p-3 text-[12px] shadow-xl ${width} ${
          align === "right" ? "right-0" : "left-0"
        }`}
        data-testid={`${testId}-panel`}
      >
        {children}
      </div>
    </div>
  );
}
