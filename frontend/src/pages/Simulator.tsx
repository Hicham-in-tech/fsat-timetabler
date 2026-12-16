import { DndContext, DragOverlay, PointerSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Redo2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { useList, useTerm, useVersions } from "@/api/hooks";
import type { Cell, GridData, MoveValidation, RepairProposal, SessionView, Version, Violation } from "@/api/types";
import { Badge, Dialog, Empty, NoVersion, PageHeader, Skeleton } from "@/components/ui";
import { Board, type Grid } from "@/features/simulator/Board";
import { CardBody, SessionCard } from "@/features/simulator/cards";
import { Inspector } from "@/features/simulator/Inspector";
import { t } from "@/lib/i18n";
import { DAYS, formatTime } from "@/lib/time";
import { toastError, useApp } from "@/stores/app";

const VIEWS = ["promotion", "teacher", "room", "multi"] as const;
type View = (typeof VIEWS)[number];
const SOURCES: Record<View, [resource: string, label: string, param: string]> = {
  promotion: ["promotions", "code", "promotion_id"],
  multi: ["promotions", "code", "promotion_id"],
  teacher: ["teachers", "display_name", "teacher_id"],
  room: ["rooms", "name", "room_id"],
};

interface Target {
  session: SessionView;
  day: string;
  slot_index: number;
}

export default function Simulator() {
  const { versionId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const toast = useApp((s) => s.toast);
  const { term, loading } = useTerm();
  const versions = useVersions(term?.id);
  const id = versionId ?? versions.data?.find((v) => v.status === "DRAFT")?.id ?? versions.data?.[0]?.id;

  const view = (VIEWS as readonly string[]).includes(params.get("view") ?? "") ? (params.get("view") as View) : "promotion";
  const [resource, labelKey, param] = SOURCES[view];
  const items = useList(resource, resource === "promotions" && term ? `&term_id=${term.id}` : "");
  const picked = params.get("id");
  const entity = items.data?.find((x) => x.id === picked) ?? items.data?.[0];
  const [multi, setMulti] = useState<string[]>([]);
  const shown: string[] =
    view === "multi" ? (multi.length ? multi : (items.data ?? []).slice(0, 2).map((x) => x.id)) : entity ? [entity.id] : [];

  const version = useQuery({ queryKey: ["version", id], queryFn: () => api.get<Version>(`/versions/${id}`), enabled: !!id });
  // Any change to the version bumps its history, which invalidates heatmaps and the inspector.
  const revision = `${version.dataUpdatedAt}`;
  const grids = useList("time-grids");
  const workingDays = useList("working-days");
  const boards = useQueries({
    queries: shown.map((entityId) => ({
      queryKey: ["assignments", id, param, entityId],
      queryFn: () => api.get<GridData>(`/versions/${id}/assignments?${param}=${entityId}`),
      enabled: !!id,
    })),
  });
  const report = useQuery({
    queryKey: ["report", id],
    queryFn: () => api.get<{ violations: Violation[]; hard_count: number; soft_penalty: number }>(`/versions/${id}/report`),
    enabled: !!id,
  });

  const [selected, setSelected] = useState<string | null>(null);
  const [dragging, setDragging] = useState<SessionView | null>(null);
  const [conflict, setConflict] = useState<(Target & { hard: Violation[] }) | null>(null);
  const [proposal, setProposal] = useState<(RepairProposal & { target: Target }) | null>(null);
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);

  const sessions = new Map<string, SessionView>();
  boards.forEach((b) => [...(b.data?.assignments ?? []), ...(b.data?.unplaced ?? [])].forEach((s) => sessions.set(s.session_id, s)));
  const unplaced = [...sessions.values()].filter((s) => !s.day);

  const heatmap = useQuery({
    queryKey: ["heatmap", id, dragging?.session_id, revision],
    queryFn: () => api.get<Cell[]>(`/versions/${id}/moves/heatmap?session_id=${dragging!.session_id}`),
    enabled: !!dragging,
  });
  const compared = useQuery({
    queryKey: ["compare", reference, id],
    queryFn: () => api.get<{ moved: { from: SessionView; session: SessionView }[] }>(`/versions/compare?a=${reference}&b=${id}`),
    enabled: !!reference && !!id && reference !== id,
  });
  const ghosts = (reference ? (compared.data?.moved ?? []) : []).filter((c) => sessions.has(c.session.session_id)).map((c) => c.from);

  const readOnly = !version.data || !["DRAFT", "SIMULATION"].includes(version.data.status);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  const refresh = useCallback(async () => {
    await Promise.all(
      ["version", "assignments", "report", "versions", "dashboard", "compare"].map((key) => client.invalidateQueries({ queryKey: [key] })),
    );
  }, [client]);

  const run = useCallback(
    async (action: () => Promise<unknown>, message?: string) => {
      setBusy(true);
      try {
        await action();
        await refresh();
        if (message) toast(message);
      } catch (e) {
        toastError(e);
      } finally {
        setBusy(false);
      }
    },
    [refresh, toast],
  );

  const body = ({ session, day, slot_index }: Target, roomId?: string) => ({
    session_id: session.session_id,
    day,
    slot_index,
    room_id: roomId ?? null,
  });

  const move = async (target: Target, roomId?: string) => {
    if (readOnly || busy) return;
    if (target.session.locked) return toast(t("simulator.locked"), "warn");
    try {
      const result = await api.post<MoveValidation>(`/versions/${id}/moves/validate`, body(target, roomId));
      if (result.hard.length) return setConflict({ ...target, hard: result.hard });
      const notes = result.soft.map((v) => v.code).join(", ");
      await run(
        () => api.post(`/versions/${id}/moves/apply`, body(target, result.room_id ?? undefined)),
        `${t("simulator.moved")} ${result.delta > 0 ? "+" : ""}${result.delta}${notes && ` : ${notes}`}`,
      );
    } catch (e) {
      toastError(e);
    }
  };

  const repair = async (target: Target) => {
    setConflict(null);
    setBusy(true);
    try {
      const result = await api.post<RepairProposal>(`/versions/${id}/moves/repair`, body(target));
      if (result.ok) setProposal({ ...result, target });
      else toast(result.message_fr, "warn");
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  const undoRedo = useCallback((kind: "undo" | "redo") => run(() => api.post(`/versions/${id}/moves/${kind}`)), [id, run]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z" || readOnly) return;
      if ((e.target as HTMLElement).matches("input, textarea, select")) return;
      e.preventDefault();
      undoRedo(e.shiftKey ? "redo" : "undo");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undoRedo, readOnly]);

  const gridByCode = new Map<string, Grid>((grids.data ?? []).map((g) => [g.code, g as unknown as Grid]));
  const enabledDays = DAYS.filter((d) => workingDays.data?.some((w) => w.day === d && w.enabled));

  const moveByKey = (session: SessionView, dayStep: number, slotStep: number) => {
    const slots = gridByCode.get(session.grid)!.slots;
    const day = enabledDays[enabledDays.indexOf(session.day!) + dayStep];
    const slot = slots[slots.findIndex((s) => s.index === session.slot_index) + slotStep];
    setSelected(session.session_id);
    if (day && slot) move({ session, day, slot_index: slot.index });
  };

  const drop = (event: DragEndEvent) => {
    const session = dragging;
    setDragging(null);
    if (!session || !event.over) return;
    const [, grid, day, slot] = String(event.over.id).split("|");
    if (grid !== session.grid) return toast(t("simulator.OUT"), "warn");
    if (day === session.day && Number(slot) === session.slot_index) return;
    setSelected(session.session_id);
    move({ session, day, slot_index: Number(slot) });
  };

  const setView = (next: Record<string, string>) => setParams({ view, ...(entity ? { id: entity.id } : {}), ...next });

  if (loading || versions.isLoading) return <Skeleton rows={10} />;
  if (!term || !id)
    return (
      <>
        <PageHeader title={t("nav.simulator")} />
        {term ? <NoVersion /> : <Empty action />}
      </>
    );
  if (!version.data || !grids.data || !workingDays.data) return <Skeleton rows={10} />;

  const hard = report.data?.violations.filter((v) => v.severity === "HARD") ?? [];
  const soft = report.data?.violations.filter((v) => v.severity !== "HARD") ?? [];
  const selectedSession = selected ? sessions.get(selected) : undefined;

  /** Jump to the first involved session, switching to one of its promotions if needed. */
  const focus = async (violation: Violation) => {
    const sid = violation.sessions[0];
    if (!sid) return;
    setSelected(sid);
    if (sessions.has(sid)) return;
    const all = await api.get<GridData>(`/versions/${id}/assignments`);
    const found = [...all.assignments, ...all.unplaced].find((s) => s.session_id === sid);
    if (found) setParams({ view: "promotion", id: found.promotion_ids[0] });
  };

  const violationList = (title: string, list: Violation[], tone: "bad" | "warn") => (
    <details open={tone === "bad" && list.length > 0}>
      <summary className="cursor-pointer font-medium">
        {title} <Badge tone={list.length ? tone : "ok"}>{list.length}</Badge>
      </summary>
      <ul className="mt-1 max-h-60 space-y-1 overflow-auto">
        {list.slice(0, 100).map((v, i) => (
          <li key={i}>
            <button className="w-full rounded p-1 text-start text-xs hover:bg-line/50" onClick={() => focus(v)}>
              <b>{v.code}</b> {v.message_fr}
            </button>
          </li>
        ))}
      </ul>
    </details>
  );

  return (
    <>
      <PageHeader title={t("nav.simulator")}>
        <select
          className="input !w-auto"
          aria-label={t("exports.version")}
          value={id}
          onChange={(e) => navigate(`/simulator/${e.target.value}?${params}`)}
        >
          {versions.data?.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name} — {t(`status.${v.status}`)}
            </option>
          ))}
        </select>
        <select
          className="input !w-auto"
          aria-label={t("versions.compare")}
          value={reference}
          onChange={(e) => setReference(e.target.value)}
        >
          <option value="">{t("versions.compare")}…</option>
          {versions.data
            ?.filter((v) => v.id !== id)
            .map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
        </select>
      </PageHeader>

      {readOnly && (
        <div className="card mb-3 flex flex-wrap items-center gap-3 border-warn p-3">
          🔒 {t("simulator.readOnly")}
          <button
            className="btn btn-primary ms-auto"
            onClick={async () => {
              try {
                const copy = await api.post<Version>(`/versions/${id}/clone`, { name: `${version.data!.name} (copie)`, status: "DRAFT" });
                await client.invalidateQueries({ queryKey: ["versions"] });
                navigate(`/simulator/${copy.id}?${params}`);
              } catch (e) {
                toastError(e);
              }
            }}
          >
            {t("simulator.clone")}
          </button>
        </div>
      )}

      <DndContext
        sensors={sensors}
        onDragStart={(e) => setDragging(sessions.get(String(e.active.id)) ?? null)}
        onDragCancel={() => setDragging(null)}
        onDragEnd={drop}
      >
        <div className="grid gap-3 xl:grid-cols-[230px_minmax(0,1fr)_280px]">
          <aside className="card space-y-3 self-start p-3">
            <label className="block">
              <span className="label">{t("simulator.view")}</span>
              <select className="input" value={view} onChange={(e) => setParams({ view: e.target.value })}>
                {VIEWS.map((v) => (
                  <option key={v} value={v}>
                    {t(`simulator.${v}`)}
                  </option>
                ))}
              </select>
            </label>
            {view === "multi" ? (
              <select
                multiple
                size={8}
                className="input"
                aria-label={t("simulator.multi")}
                value={shown}
                onChange={(e) => setMulti([...e.target.selectedOptions].map((o) => o.value).slice(0, 4))}
              >
                {items.data?.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.code}
                  </option>
                ))}
              </select>
            ) : (
              <select
                className="input"
                aria-label={t(`simulator.${view}`)}
                value={entity?.id ?? ""}
                onChange={(e) => setView({ id: e.target.value })}
              >
                {items.data?.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x[labelKey]}
                  </option>
                ))}
              </select>
            )}

            <div>
              <span className="label">
                {t("simulator.unplaced")} ({unplaced.length})
              </span>
              <ul className="max-h-60 space-y-1 overflow-auto">
                {unplaced.map((s) => (
                  <li key={s.session_id}>
                    <SessionCard
                      session={s}
                      selected={selected === s.session_id}
                      disabled={readOnly}
                      onSelect={() => setSelected(s.session_id)}
                    />
                  </li>
                ))}
              </ul>
            </div>
            {violationList(t("simulator.conflicts"), hard, "bad")}
            {violationList(t("simulator.warnings"), soft, "warn")}
          </aside>

          <section className="min-w-0">
            <div className="card mb-2 flex flex-wrap items-center gap-2 p-2">
              <button className="btn" onClick={() => undoRedo("undo")} disabled={readOnly || busy || !version.data.history?.undo}>
                <Undo2 size={14} /> {t("simulator.undo")}
              </button>
              <button className="btn" onClick={() => undoRedo("redo")} disabled={readOnly || busy || !version.data.history?.redo}>
                <Redo2 size={14} /> {t("simulator.redo")}
              </button>
              <span className="ms-auto font-mono text-xs" aria-live="polite">
                <span className={hard.length ? "text-bad" : "text-ok"}>
                  {hard.length ? "✕" : "✓"} {report.data?.hard_count ?? "…"} {t("simulator.conflicts")}
                </span>{" "}
                · {soft.length} {t("simulator.warnings")} · {t("simulator.score")} {report.data?.soft_penalty ?? "…"}
              </span>
            </div>

            <div className="flex gap-3 overflow-x-auto pb-2">
              {boards.map((board, i) => {
                if (!board.data) return <Skeleton key={shown[i]} rows={8} />;
                const codes = [...new Set([...board.data.assignments, ...board.data.unplaced].map((s) => s.grid))];
                const list = codes.length ? codes : [grids.data[0]?.code];
                const title = items.data?.find((x) => x.id === shown[i])?.[labelKey];
                return (
                  <div key={shown[i]} className="min-w-0 flex-1 space-y-4">
                    {list.map((code) => {
                      const grid = gridByCode.get(code);
                      if (!grid) return null;
                      return (
                        <Board
                          key={code}
                          id={shown[i]}
                          title={title}
                          grid={grid}
                          days={enabledDays}
                          data={board.data!}
                          ghosts={ghosts.filter((g) =>
                            view === "teacher"
                              ? g.teacher_ids.includes(shown[i])
                              : view === "room"
                                ? g.room_id === shown[i]
                                : g.promotion_ids.includes(shown[i]),
                          )}
                          dragged={dragging}
                          heatmap={heatmap.data ?? []}
                          selected={selected}
                          readOnly={readOnly}
                          onSelect={setSelected}
                          onMove={moveByKey}
                        />
                      );
                    })}
                  </div>
                );
              })}
            </div>
            <p className="text-xs text-muted">
              ✓ {t("simulator.OK")} · ⚠ {t("simulator.DEGRADE")} · ✕ {t("simulator.HARD")} · ⊘ {t("simulator.OUT")}
              {reference && ` · ⤺ ${t("versions.compare")}`}
            </p>
          </section>

          <aside className="card self-start p-3">
            <h2 className="mb-2 font-semibold">{t("simulator.inspector")}</h2>
            <Inspector
              versionId={id}
              revision={revision}
              session={selectedSession}
              readOnly={readOnly}
              onRoom={(roomId) =>
                move({ session: selectedSession!, day: selectedSession!.day!, slot_index: selectedSession!.slot_index! }, roomId)
              }
              onLock={() =>
                run(
                  () =>
                    api.post(`/versions/${id}/assignments/${selectedSession!.assignment_id}/lock`, {
                      locked: !selectedSession!.locked,
                    }),
                  t("common.saved"),
                )
              }
              onUnplace={() => run(() => api.post(`/versions/${id}/moves/apply`, { session_id: selected, day: null }))}
              onRepair={() => repair({ session: selectedSession!, day: selectedSession!.day!, slot_index: selectedSession!.slot_index! })}
            />
          </aside>
        </div>
        <DragOverlay>
          {dragging && (
            <div className="card w-40 p-1.5 text-[11px] leading-tight shadow-xl">
              <CardBody session={dragging} />
            </div>
          )}
        </DragOverlay>
      </DndContext>

      {conflict && (
        <Dialog title={t("simulator.conflictTitle")} onClose={() => setConflict(null)}>
          <ul className="mb-4 space-y-1">
            {conflict.hard.map((v, i) => (
              <li key={i} className="rounded bg-bad/10 p-2">
                ✕ <b>{v.code}</b> {v.message_fr}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap justify-end gap-2">
            <button className="btn" onClick={() => setConflict(null)} autoFocus>
              {t("common.cancel")}
            </button>
            <button className="btn btn-primary" onClick={() => repair(conflict)}>
              {t("simulator.repair")}
            </button>
            <button
              className="btn btn-danger"
              onClick={() => {
                const target = conflict;
                setConflict(null);
                run(() => api.post(`/versions/${id}/moves/apply`, { ...body(target), force: true }));
              }}
            >
              {t("simulator.force")}
            </button>
          </div>
        </Dialog>
      )}

      {proposal && (
        <Dialog title={t("simulator.repairTitle")} onClose={() => setProposal(null)} wide>
          <p className="mb-2">
            {proposal.message_fr} ({t("versions.delta")} : {proposal.delta > 0 ? "+" : ""}
            {proposal.delta})
          </p>
          <ul className="mb-4 space-y-2">
            {proposal.diff.map((d) => {
              const slots = gridByCode.get(sessions.get(d.session_id)?.grid ?? proposal.target.session.grid)?.slots;
              const where = (p: { day: string; slot_index: number; room: string | null }) =>
                `${t(`days.${p.day}`)} ${formatTime(slots?.find((s) => s.index === p.slot_index)?.start_minute ?? 0)} · ${p.room ?? "—"}`;
              return (
                <li key={d.session_id} className="rounded border border-line p-2">
                  <b>{d.label}</b>
                  <div>
                    <span className="text-muted line-through">{d.from ? where(d.from) : t("simulator.unplaced")}</span> → {where(d.to)}
                  </div>
                </li>
              );
            })}
          </ul>
          <div className="flex justify-end gap-2">
            <button className="btn" onClick={() => setProposal(null)}>
              {t("simulator.reject")}
            </button>
            <button
              className="btn btn-primary"
              onClick={() => {
                const changes = proposal.diff.map((d) => ({
                  session_id: d.session_id,
                  day: d.to.day,
                  slot_index: d.to.slot_index,
                  room_id: d.to.room_id,
                }));
                setProposal(null);
                run(() => api.post(`/versions/${id}/moves/repair/accept`, { changes }), t("common.saved"));
              }}
            >
              {t("simulator.accept")}
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}
