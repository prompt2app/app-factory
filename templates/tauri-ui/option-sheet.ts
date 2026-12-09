// Bottom-sheet picker for phones: use it instead of <select> on Tauri Android / iOS (and touch-only screens).
// Android's WebView draws <select> as the system single-choice dialog, which cannot be styled.
// Copy this file to src/ui/option-sheet.ts. No dependencies; works in the browser preview too.
// Theme: set --os-bg, --os-fg, --os-accent on :root in the app's CSS to match the app (fallbacks below).

export interface PickOption<T extends string = string> {
  value: T;
  label: string;
  disabled?: boolean;
}

export interface PickOptions<T extends string = string> {
  title?: string;
  options: PickOption<T>[];
  /** The currently chosen value, highlighted and focused first. */
  value?: T | null;
  cancelText?: string;
}

/** True on phones and touch-only screens: show pickOption() there, a native <select> elsewhere. */
export function isPhoneUi(): boolean {
  if (typeof navigator !== "undefined" && /Android|iPhone|iPad|iPod/i.test(navigator.userAgent)) return true;
  return typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
}

const STYLE_ID = "option-sheet-style";
const CSS = `
.os-backdrop{position:fixed;inset:0;z-index:9999;display:flex;align-items:flex-end;justify-content:center;background:rgba(0,0,0,.45);animation:os-fade .15s ease-out}
.os-sheet{box-sizing:border-box;width:100%;max-width:560px;max-height:72vh;display:flex;flex-direction:column;padding:8px 0 calc(10px + env(safe-area-inset-bottom,0px));border-radius:16px 16px 0 0;background:var(--os-bg,#fff);color:var(--os-fg,#1c1c1e);box-shadow:0 -8px 30px rgba(0,0,0,.2);animation:os-up .18s ease-out}
.os-title{padding:10px 20px 8px;text-align:center;font-size:13px;opacity:.6}
.os-list{overflow-y:auto;padding:0 8px;-webkit-overflow-scrolling:touch}
.os-item{display:flex;align-items:center;justify-content:space-between;gap:12px;box-sizing:border-box;width:100%;min-height:52px;padding:0 14px;border:0;border-radius:10px;background:transparent;color:inherit;font:inherit;font-size:16px;text-align:left;cursor:pointer}
.os-item:active,.os-item:focus-visible{outline:none;background:rgba(127,127,127,.15)}
.os-item[aria-selected="true"]{color:var(--os-accent,#0a7d4f);font-weight:600}
.os-item:disabled{opacity:.4;cursor:not-allowed}
.os-check{font-size:18px;line-height:1}
.os-cancel{margin:8px 16px 0;min-height:50px;border:0;border-radius:12px;background:rgba(127,127,127,.15);color:inherit;font:inherit;font-size:16px;font-weight:600;cursor:pointer}
@keyframes os-fade{from{opacity:0}}
@keyframes os-up{from{transform:translateY(40px);opacity:0}}
@media (prefers-color-scheme: dark){:root{--os-bg:#2c2c2e;--os-fg:#f2f2f7}}
@media (prefers-reduced-motion: reduce){.os-backdrop,.os-sheet{animation:none}}
`;

function injectStyle(): void {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = CSS;
  document.head.appendChild(style);
}

/** Opens the sheet. Resolves to the chosen value, or null when cancelled (Cancel, backdrop tap, Escape). */
export function pickOption<T extends string = string>(opts: PickOptions<T>): Promise<T | null> {
  injectStyle();
  return new Promise<T | null>((resolve) => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const backdrop = document.createElement("div");
    backdrop.className = "os-backdrop";
    const sheet = document.createElement("div");
    sheet.className = "os-sheet";
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    if (opts.title) {
      const title = document.createElement("div");
      title.className = "os-title";
      title.textContent = opts.title;
      sheet.appendChild(title);
    }
    const list = document.createElement("div");
    list.className = "os-list";
    list.setAttribute("role", "listbox");
    const items: HTMLButtonElement[] = [];
    let initial: HTMLButtonElement | null = null;

    const close = (result: T | null): void => {
      document.removeEventListener("keydown", onKey, true);
      backdrop.remove();
      previous?.focus?.();
      resolve(result);
    };
    const move = (step: number): void => {
      const enabled = items.filter((b) => !b.disabled);
      if (enabled.length === 0) return;
      const i = enabled.indexOf(document.activeElement as HTMLButtonElement);
      const next = enabled[(i + step + enabled.length) % enabled.length];
      next.focus();
    };
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") { e.preventDefault(); close(null); }
      else if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    };

    for (const opt of opts.options) {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "os-item";
      item.setAttribute("role", "option");
      const selected = opt.value === opts.value;
      item.setAttribute("aria-selected", String(selected));
      item.disabled = !!opt.disabled;
      const label = document.createElement("span");
      label.textContent = opt.label;
      const mark = document.createElement("span");
      mark.className = "os-check";
      mark.textContent = selected ? "✓" : "";
      item.append(label, mark);
      item.addEventListener("click", () => close(opt.value));
      if (selected && !initial) initial = item;
      items.push(item);
      list.appendChild(item);
    }
    sheet.appendChild(list);

    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "os-cancel";
    cancel.textContent = opts.cancelText ?? "取消";
    cancel.addEventListener("click", () => close(null));
    sheet.appendChild(cancel);

    backdrop.appendChild(sheet);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(null); });
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(backdrop);
    (initial ?? items.find((b) => !b.disabled) ?? cancel).focus();
  });
}
