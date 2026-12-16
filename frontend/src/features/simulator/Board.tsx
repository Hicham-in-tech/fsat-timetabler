import type { Cell, GridData, SessionView, TimeSlot } from "@/api/types";
import { t } from "@/lib/i18n";
import { formatTime, overlaps } from "@/lib/time";
import { DropCell, SessionCard } from "./cards";

export interface Grid {
  code: string;
  name: string;
  slots: TimeSlot[];
}

/** One week table per time grid: rows are slots, columns are days. */
export function Board({
  id,
  title,
  grid,
  days,
  data,
  ghosts,
  dragged,
  heatmap,
  selected,
  readOnly,
  onSelect,
  onMove,
}: {
  id: string;
  title?: string;
  grid: Grid;
  days: string[];
  data: GridData;
  ghosts: SessionView[];
  dragged: SessionView | null;
  heatmap: Cell[];
  selected: string | null;
  readOnly: boolean;
  onSelect: (sid: string) => void;
  onMove: (session: SessionView, dayStep: number, slotStep: number) => void;
}) {
  const sessions = data.assignments.filter((s) => s.grid === grid.code);
  // Drop targets and heatmap only make sense on the dragged session's own grid.
  const cells = new Map(dragged?.grid === grid.code ? heatmap.map((c) => [`${c.day}:${c.slot_index}`, c]) : []);

  return (
    <div className="min-w-0 flex-1">
      <h3 className="mb-1 font-semibold">
        {title} <span className="text-xs font-normal text-muted">{grid.name}</span>
      </h3>
      <table className="w-full table-fixed border-collapse" style={{ minWidth: days.length * 112 + 70 }}>
        <thead>
          <tr>
            <th className="w-[70px]" />
            {days.map((d) => (
              <th key={d} className="border border-line bg-card py-1 text-xs">
                {t(`days.${d}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.slots.map((slot, row) => (
            <tr key={slot.index}>
              <th className="border border-line bg-card p-1 font-mono text-[11px] font-normal">
                {formatTime(slot.start_minute)}
                <br />
                {formatTime(slot.end_minute)}
              </th>
              {days.map((day) => {
                const starting = sessions.filter((s) => s.day === day && s.slot_index === slot.index);
                const continuing = sessions.filter(
                  (s) =>
                    s.day === day &&
                    s.duration > 1 &&
                    grid.slots.findIndex((x) => x.index === s.slot_index) < row &&
                    overlaps(s.start!, s.end!, slot.start_minute, slot.end_minute),
                );
                const reserved = data.external.filter((w) => w.day === day && overlaps(w.start, w.end, slot.start_minute, slot.end_minute));
                const ghost = ghosts.filter((s) => s.grid === grid.code && s.day === day && s.slot_index === slot.index);
                return (
                  <DropCell
                    key={day}
                    id={`${id}|${grid.code}|${day}|${slot.index}`}
                    cell={cells.get(`${day}:${slot.index}`)}
                    midday={slot.is_midday}
                  >
                    {starting.map((s) => (
                      <SessionCard
                        key={s.session_id}
                        session={s}
                        selected={selected === s.session_id}
                        disabled={readOnly}
                        onSelect={() => onSelect(s.session_id)}
                        onMove={readOnly ? undefined : (dx, dy) => onMove(s, dx, dy)}
                      />
                    ))}
                    {continuing.map((s) => (
                      <button
                        key={s.session_id}
                        onClick={() => onSelect(s.session_id)}
                        className="block w-full truncate rounded border border-dashed p-1 text-start text-[10px]"
                        style={{ borderColor: s.color }}
                      >
                        ↳ {s.kind} {s.module_code}
                      </button>
                    ))}
                    {reserved.map((w) => (
                      <div key={w.owner + w.start} className="hatched rounded bg-muted/30 p-1 text-[10px]">
                        {t("simulator.external")} {w.owner}
                      </div>
                    ))}
                    {ghost.map((s) => (
                      <button
                        key={`ghost-${s.session_id}`}
                        onClick={() => onSelect(s.session_id)}
                        className="block w-full truncate rounded border-2 border-dashed border-muted p-1 text-start text-[10px] text-muted"
                      >
                        ⤺ {s.kind} {s.module_code} · {s.room ?? "—"}
                      </button>
                    ))}
                  </DropCell>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
