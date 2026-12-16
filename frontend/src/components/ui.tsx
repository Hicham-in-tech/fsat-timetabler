import clsx from "clsx";
import { CalendarDays, X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { list, t } from "@/lib/i18n";
import { useApp } from "@/stores/app";

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-3xl font-extrabold">{title}</h1>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
    </label>
  );
}

export function Badge({ tone = "muted", children }: { tone?: "ok" | "warn" | "bad" | "info" | "muted"; children: ReactNode }) {
  const tones = {
    ok: "border-ok/40 bg-ok/10 text-ok",
    warn: "border-warn/50 bg-warn/10 text-amber-700 dark:text-warn",
    bad: "border-bad/40 bg-bad/10 text-bad",
    info: "border-info/40 bg-info/10 text-info",
    muted: "border-line text-muted",
  };
  return (
    <span className={clsx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium", tones[tone])}>
      {children}
    </span>
  );
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label={t("common.loading")}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-8 animate-pulse rounded bg-line/60" />
      ))}
    </div>
  );
}

export function Empty({ message, action }: { message?: string; action?: boolean }) {
  return (
    <div className="card flex flex-col items-center gap-3 p-10 text-center text-muted">
      <span className="grid h-12 w-12 place-items-center rounded-md bg-accent text-ink">
        <CalendarDays aria-hidden />
      </span>
      <p>{message ?? t("common.empty")}</p>
      {action && (
        <Link to="/import" className="btn btn-primary">
          {t("common.importFirst")}
        </Link>
      )}
    </div>
  );
}

/** Dashboard, Versions, Simulator and Exports show a generated timetable: say so and lead to the generator. */
export function NoVersion() {
  return (
    <div className="card flex flex-col items-start gap-3 border-t-[3px] border-t-fg p-8">
      <h2 className="text-2xl font-extrabold">{t("noVersion.title")}</h2>
      <p className="max-w-prose text-muted">{t("noVersion.text")}</p>
      <ol className="grid w-full gap-3 md:grid-cols-3">
        {list("noVersion.steps").map((step, i) => (
          <li key={step} className="rounded-md bg-soft p-3">
            <b className="block text-base">{i + 1}</b>
            {step}
          </li>
        ))}
      </ol>
      <Link to="/generate" className="btn btn-accent">
        {t("generate.title")}
      </Link>
    </div>
  );
}

/** Modal dialog, or a side sheet when ``side`` is set. */
export function Dialog({
  title,
  onClose,
  children,
  side,
  wide,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  side?: boolean;
  wide?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div
      className={clsx("fixed inset-0 z-40 flex bg-black/40", side ? "justify-end" : "items-center justify-center p-4")}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={clsx(
          "card flex flex-col shadow-xl",
          side ? "h-full w-full max-w-md rounded-none" : clsx("max-h-[85vh] w-full", wide ? "max-w-3xl" : "max-w-lg"),
        )}
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 className="font-extrabold">{title}</h2>
          <button className="btn btn-ghost !p-1" onClick={onClose} aria-label={t("common.close")}>
            <X size={16} />
          </button>
        </div>
        <div className="overflow-auto p-4">{children}</div>
      </div>
    </div>
  );
}

export function Toasts() {
  const { toasts, dismiss } = useApp();
  return (
    <div className="fixed bottom-4 end-4 z-50 flex w-96 max-w-[90vw] flex-col gap-2" aria-live="polite">
      {toasts.map((toast) => (
        <button
          key={toast.id}
          onClick={() => dismiss(toast.id)}
          className={clsx(
            "card border-s-4 p-3 text-start shadow-lg",
            toast.tone === "ok" && "border-s-ok",
            toast.tone === "warn" && "border-s-warn",
            toast.tone === "bad" && "border-s-bad",
          )}
        >
          <span aria-hidden>{toast.tone === "ok" ? "✓ " : toast.tone === "warn" ? "⚠ " : "✕ "}</span>
          {toast.message}
        </button>
      ))}
    </div>
  );
}
