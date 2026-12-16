import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Link } from "react-router-dom";
import { Bar, BarChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/api/client";
import { useTerm, useVersions } from "@/api/hooks";
import type { Version } from "@/api/types";
import { Badge, Empty, NoVersion, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { useState } from "react";

interface Data {
  version: Version;
  kpis: { placed: number; total: number; hard: number; soft_penalty: number; room_occupancy: number; midday: number; saturday: number };
  days: string[];
  slots: { index: number; label: string }[];
  occupancy: { room_id: string; room: string; cells: string[] }[];
  teacher_loads: { teacher_id: string; teacher: string; slots: number }[];
  top_penalties: { code: string; name_fr: string; count: number; penalty: number }[];
  promotions: { promotion_id: string; promotion: string; color: string; per_day: number[]; placed: number; total: number }[];
  activity: { at: string; user: string; action: string; entity: string }[];
}

const LOAD_THRESHOLD = 10;

export default function Dashboard() {
  const { term, loading } = useTerm();
  const versions = useVersions(term?.id);
  const [versionId, setVersionId] = useState("");
  const version =
    versions.data?.find((v) => v.id === versionId) ?? versions.data?.find((v) => v.status === "PUBLISHED") ?? versions.data?.[0];
  const query = useQuery({
    queryKey: ["dashboard", version?.id],
    queryFn: () => api.get<Data>(`/dashboard?version_id=${version!.id}`),
    enabled: !!version,
  });

  if (loading || versions.isLoading) return <Skeleton rows={8} />;
  if (!term) return <Empty action />;
  if (!version)
    return (
      <>
        <PageHeader title={t("nav.dashboard")} />
        <NoVersion />
      </>
    );
  const data = query.data;
  if (!data) return <Skeleton rows={8} />;
  const { kpis } = data;

  const cards: [string, string, boolean?][] = [
    [t("dashboard.placed"), `${kpis.placed} / ${kpis.total}`],
    [t("dashboard.hard"), String(kpis.hard), kpis.hard > 0],
    [t("dashboard.score"), String(kpis.soft_penalty)],
    [t("dashboard.occupancy"), `${Math.round(kpis.room_occupancy * 100)} %`],
    [t("dashboard.midday"), String(kpis.midday)],
    [t("dashboard.saturday"), String(kpis.saturday)],
  ];

  return (
    <>
      <PageHeader title={t("nav.dashboard")}>
        <select
          className="input !w-auto"
          aria-label={t("exports.version")}
          value={version.id}
          onChange={(e) => setVersionId(e.target.value)}
        >
          {versions.data?.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
        <Badge tone={version.status === "PUBLISHED" ? "ok" : "info"}>{t(`status.${version.status}`)}</Badge>
      </PageHeader>

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {cards.map(([label, value, alert], i) => (
          <div key={label} className={clsx("rounded p-4", i === 0 ? "bg-accent text-ink" : "bg-soft", alert && "ring-2 ring-bad")}>
            <div className={clsx("text-3xl font-extrabold leading-tight", alert && "text-bad")}>
              {alert && "● "}
              {value}
            </div>
            <div className={clsx("text-xs font-medium", i !== 0 && "text-muted")}>{label}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-[2fr_1fr]">
        <section className="card overflow-x-auto p-4">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-semibold">{t("dashboard.roomMap")}</h2>
            <span className="flex gap-3 text-xs">
              <span>
                <i className="me-1 inline-block h-3 w-3 rounded-sm bg-primary align-middle" />F = {t("dashboard.fsat")}
              </span>
              <span>
                <i className="hatched me-1 inline-block h-3 w-3 rounded-sm bg-muted/60 align-middle" />E = {t("dashboard.external")}
              </span>
            </span>
          </div>
          <table className="text-[10px]">
            <thead>
              <tr>
                <th />
                {data.days.map((d) => (
                  <th key={d} colSpan={data.slots.length} className="border-s-2 border-card px-1">
                    {t(`days.${d}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[...data.occupancy]
                .sort((a, b) => a.room.localeCompare(b.room, "fr", { numeric: true }))
                .map((room) => (
                  <tr key={room.room_id}>
                    <th className="whitespace-nowrap pe-2 text-start font-normal">{room.room}</th>
                    {room.cells.map((cell, i) => (
                      <td
                        key={i}
                        title={`${room.room} — ${t(`days.${data.days[Math.floor(i / data.slots.length)]}`)} ${data.slots[i % data.slots.length].label}`}
                        className={clsx("p-px", i % data.slots.length === 0 && "border-s-2 border-card")}
                      >
                        <div
                          className={clsx(
                            "grid h-4 w-4 place-items-center rounded-sm text-[8px]",
                            cell === "F" ? "bg-primary text-bg" : cell === "E" ? "hatched bg-muted/60 text-white" : "bg-line/60",
                          )}
                        >
                          {cell}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
            </tbody>
          </table>
        </section>

        <section className="card p-4">
          <h2 className="mb-2 font-semibold">{t("dashboard.teacherLoad")}</h2>
          <div className="max-h-[560px] overflow-auto">
            <div style={{ height: data.teacher_loads.length * 20 + 30 }}>
              <ResponsiveContainer>
                <BarChart data={data.teacher_loads} layout="vertical">
                  <XAxis type="number" stroke="currentColor" fontSize={11} />
                  <YAxis type="category" dataKey="teacher" width={130} stroke="currentColor" fontSize={10} interval={0} />
                  <Tooltip contentStyle={{ background: "rgb(var(--card))", borderColor: "rgb(var(--line))" }} />
                  <ReferenceLine x={LOAD_THRESHOLD} stroke="#DC2626" strokeDasharray="4 4" />
                  <Bar dataKey="slots" name={t("dashboard.teacherLoad")} fill="#3b6fd8" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </section>

        <section className="card p-4">
          <h2 className="mb-2 font-semibold">{t("dashboard.promotions")}</h2>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            {data.promotions.map((p) => (
              <Link
                key={p.promotion_id}
                to={`/simulator/${version.id}?view=promotion&id=${p.promotion_id}`}
                className="rounded border border-line p-2 hover:border-primary"
              >
                <div className="flex justify-between">
                  <b>{p.promotion}</b>
                  <span className="text-xs text-muted">
                    {p.placed}/{p.total}
                  </span>
                </div>
                <div className="mt-1 flex h-10 items-end gap-0.5" role="img" aria-label={p.per_day.join(", ")}>
                  {p.per_day.map((n, i) => (
                    <div
                      key={i}
                      className="flex-1 rounded-sm"
                      style={{ height: `${Math.max(6, n * 20)}%`, background: p.color }}
                      title={`${t(`days.${data.days[i]}`)} : ${n}`}
                    />
                  ))}
                </div>
              </Link>
            ))}
          </div>
        </section>

        <div className="space-y-4">
          <section className="card p-4">
            <h2 className="mb-2 font-semibold">{t("dashboard.topPenalties")}</h2>
            <ul className="space-y-1">
              {data.top_penalties.map((p) => (
                <li key={p.code}>
                  <Link to={`/simulator/${version.id}`} className="flex justify-between gap-2 rounded px-1 hover:bg-line/40">
                    <span>
                      <span className="font-mono text-xs text-muted">{p.code}</span> {p.name_fr}
                    </span>
                    <span className="shrink-0 font-mono">
                      {p.count} · {p.penalty}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
          <section className="card p-4">
            <h2 className="mb-2 font-semibold">{t("dashboard.activity")}</h2>
            <ul className="space-y-1 text-xs">
              {data.activity.map((a, i) => (
                <li key={i} className="flex justify-between gap-2">
                  <span>
                    {a.action} · {a.entity}
                  </span>
                  <span className="text-muted">{new Date(a.at).toLocaleString("fr-FR")}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </>
  );
}
