import { useQuery } from "@tanstack/react-query";
import { Lock, LockOpen } from "lucide-react";
import { api } from "@/api/client";
import type { MoveValidation, SessionView, Violation } from "@/api/types";
import { Badge } from "@/components/ui";
import { t } from "@/lib/i18n";
import { formatTime } from "@/lib/time";

export function Inspector({
  versionId,
  revision,
  session,
  readOnly,
  onRoom,
  onLock,
  onUnplace,
  onRepair,
}: {
  versionId: string;
  revision: string;
  session: SessionView | undefined;
  readOnly: boolean;
  onRoom: (roomId: string) => void;
  onLock: () => void;
  onUnplace: () => void;
  onRepair: () => void;
}) {
  const placed = !!session?.day;
  // Validating the current position yields this session's violations and the rooms open to it.
  const current = useQuery({
    queryKey: ["inspect", versionId, session?.session_id, revision],
    queryFn: () =>
      api.post<MoveValidation>(`/versions/${versionId}/moves/validate`, {
        session_id: session!.session_id,
        day: session!.day,
        slot_index: session!.slot_index,
        room_id: session!.room_id,
      }),
    enabled: placed,
  });

  if (!session) return <p className="text-muted">{t("simulator.selectHint")}</p>;
  const violations: Violation[] = [...(current.data?.hard ?? []), ...(current.data?.soft ?? [])];
  const frozen = readOnly || !!session.locked;

  return (
    <div className="space-y-3">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="info">{session.kind}</Badge>
          <b className="font-mono">{session.module_code}</b>
        </div>
        <p className="font-medium">{session.module_name}</p>
      </div>
      <dl className="space-y-1">
        <Row term={t("simulator.audience")}>
          {session.promotions.join("/")} · {session.audience} ({session.headcount})
        </Row>
        <Row term={t("simulator.teachers")}>{session.teachers.join(", ") || "—"}</Row>
        {placed && (
          <Row term={t(`days.${session.day}`)}>
            <span className="font-mono">
              {formatTime(session.start!)}–{formatTime(session.end!)}
            </span>
          </Row>
        )}
      </dl>

      {placed && (
        <>
          <label className="block">
            <span className="label">{t("simulator.room_")}</span>
            <select className="input" value={session.room_id ?? ""} disabled={frozen} onChange={(e) => onRoom(e.target.value)}>
              {!session.room_id && <option value="">—</option>}
              {current.data?.rooms.map((r) => (
                <option key={r.room_id} value={r.room_id} disabled={!!r.blocked_fr && r.room_id !== session.room_id}>
                  {r.room} ({r.capacity}){r.blocked_fr ? ` — ${r.blocked_fr}` : ""}
                </option>
              ))}
            </select>
          </label>

          {!frozen && !!current.data?.suggested_rooms.length && (
            <div>
              <span className="label">{t("simulator.suggestions")}</span>
              <div className="flex flex-wrap gap-1">
                {current.data.suggested_rooms.map((r) => (
                  <button key={r.room_id} className="btn !py-0.5 text-xs" onClick={() => onRoom(r.room_id)}>
                    {r.room} {r.score > 0 ? `+${r.score}` : r.score}
                  </button>
                ))}
              </div>
            </div>
          )}

          {!readOnly && (
            <div className="flex flex-wrap gap-2">
              <button className="btn" onClick={onLock}>
                {session.locked ? <LockOpen size={14} /> : <Lock size={14} />} {t(session.locked ? "simulator.unlock" : "simulator.lock")}
              </button>
              <button className="btn" onClick={onUnplace} disabled={frozen}>
                {t("simulator.unplace")}
              </button>
              {!!current.data?.hard.length && !session.locked && (
                <button className="btn btn-primary" onClick={onRepair}>
                  {t("simulator.repair")}
                </button>
              )}
            </div>
          )}

          <div>
            <span className="label">
              {t("simulator.violations")} ({violations.length})
            </span>
            <ul className="space-y-1">
              {violations.map((v, i) => (
                <li
                  key={i}
                  className={`rounded border p-2 text-xs ${v.severity === "HARD" ? "border-bad/50 bg-bad/10" : "border-warn/50 bg-warn/10"}`}
                >
                  <b>
                    {v.severity === "HARD" ? "✕" : "⚠"} {v.code}
                  </b>{" "}
                  {v.message_fr}
                  {v.severity !== "HARD" && <span className="font-mono"> (+{v.penalty})</span>}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
      {!readOnly && <p className="text-xs text-muted">{t("simulator.keyboard")}</p>}
    </div>
  );
}

function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-2">
      <dt className="w-24 shrink-0 text-muted">{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}
