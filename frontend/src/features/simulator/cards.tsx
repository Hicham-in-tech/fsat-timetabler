import { useDraggable, useDroppable } from "@dnd-kit/core";
import clsx from "clsx";
import { AlertTriangle, Lock } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import type { Cell, SessionView } from "@/api/types";
import { t } from "@/lib/i18n";
import { formatTime } from "@/lib/time";

// CM: tinted fill; TD: thick left border; TP: hatched (never colour alone: the kind is also written).
function cardStyle(s: SessionView): CSSProperties {
  return {
    backgroundColor: `color-mix(in srgb, ${s.color} 15%, rgb(var(--card)))`,
    borderInlineStartColor: s.color,
    borderInlineStartWidth: s.kind.includes("TD") ? 4 : 1,
  };
}

export function CardBody({ session }: { session: SessionView }) {
  return (
    <>
      <div className="flex items-center gap-1 font-semibold">
        {session.conflicts.length > 0 && <AlertTriangle size={12} className="shrink-0 text-bad" aria-label={t("simulator.HARD")} />}
        {session.locked && <Lock size={11} className="shrink-0" aria-label={t("simulator.locked")} />}
        <span className="truncate">
          {session.kind} {session.module_code}
        </span>
        {session.duration > 1 && <span className="ms-auto font-mono text-[10px]">×{session.duration}</span>}
      </div>
      <div className="truncate">{session.module_name}</div>
      <div className="truncate text-muted">
        {session.promotions.join("/")} · {session.audience}
      </div>
      <div className="truncate text-muted">{session.teachers.join(", ")}</div>
      {session.start != null && (
        <div className="truncate font-mono text-[10px]">
          {formatTime(session.start)}–{formatTime(session.end!)} · {session.room ?? "—"}
        </div>
      )}
    </>
  );
}

export function SessionCard({
  session,
  selected,
  disabled,
  onSelect,
  onMove,
}: {
  session: SessionView;
  selected: boolean;
  disabled: boolean;
  onSelect: () => void;
  onMove?: (dayStep: number, slotStep: number) => void;
}) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: session.session_id,
    disabled: disabled || session.locked,
  });
  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      title={session.conflicts.join("\n") || undefined}
      onClick={onSelect}
      onKeyDown={(e) => {
        const steps: Record<string, [number, number]> = {
          ArrowUp: [0, -1],
          ArrowDown: [0, 1],
          ArrowLeft: [-1, 0],
          ArrowRight: [1, 0],
        };
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect();
        } else if (steps[e.key] && onMove) {
          e.preventDefault();
          onMove(...steps[e.key]);
        }
      }}
      className={clsx(
        "rounded-lg border border-line p-1.5 text-[11px] leading-tight",
        !disabled && !session.locked && "cursor-grab",
        session.kind.includes("TP") && "hatched",
        session.conflicts.length > 0 && "pulse-bad border-bad",
        selected && "ring-2 ring-primary",
        isDragging && "opacity-30",
      )}
      style={cardStyle(session)}
    >
      <CardBody session={session} />
    </div>
  );
}

const tints: Record<Cell["status"], string> = {
  OK: "bg-ok/15 outline-ok",
  DEGRADE: "bg-warn/20 outline-warn",
  HARD: "bg-bad/15 outline-bad",
  OUT: "bg-muted/30 outline-line",
};
const icons: Record<Cell["status"], string> = { OK: "✓", DEGRADE: "⚠", HARD: "✕", OUT: "⊘" };

export function DropCell({ id, cell, midday, children }: { id: string; cell?: Cell; midday: boolean; children: ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id, disabled: cell?.status === "OUT" });
  return (
    <td
      ref={setNodeRef}
      title={cell ? `${t(`simulator.${cell.status}`)} — ${cell.reasons_fr.join("\n")}` : undefined}
      className={clsx(
        "h-24 border border-line p-1 align-top",
        midday && !cell && "bg-muted/10",
        cell && clsx(tints[cell.status], "outline outline-1 -outline-offset-2"),
        isOver && "!outline-2 ring-2 ring-inset ring-primary",
      )}
    >
      {cell && (
        <div className="flex justify-end text-[10px] font-semibold">
          {icons[cell.status]} {cell.status === "DEGRADE" && `+${cell.delta}`}
        </div>
      )}
      <div className="space-y-1">{children}</div>
    </td>
  );
}
