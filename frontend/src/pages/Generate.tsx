import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, streamEvents } from "@/api/client";
import { useList, useTerm, useVersions } from "@/api/hooks";
import type { Job } from "@/api/types";
import { Badge, Empty, Field, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { toastError } from "@/stores/app";

interface Point {
  elapsed: number;
  score: number | null;
  bound: number | null;
}
interface Finding {
  code: string;
  severity: string;
  message_fr: string;
  actions_fr: string[];
}

const RUNNING = ["QUEUED", "RUNNING"];
export const jobTone = (status: string) =>
  status === "SUCCEEDED" ? "ok" : status === "INFEASIBLE" || status === "FAILED" ? "bad" : status === "CANCELLED" ? "warn" : "info";

export default function Generate() {
  const { term, loading } = useTerm();
  const client = useQueryClient();
  const promotions = useList("promotions", term ? `&term_id=${term.id}` : "");
  const versions = useVersions(term?.id);
  const profiles = useQuery({
    queryKey: ["profiles"],
    queryFn: () => api.get<{ id: string; name: string; is_default: boolean }[]>("/constraint-profiles"),
  });
  const jobs = useQuery({
    queryKey: ["jobs", term?.id],
    queryFn: () => api.get<Job[]>(`/solver/jobs?term_id=${term!.id}`),
    enabled: !!term,
  });
  const precheck = useQuery({
    queryKey: ["precheck", term?.id],
    queryFn: () => api.get<Finding[]>(`/terms/${term!.id}/precheck`),
    enabled: !!term,
  });
  const [jobId, setJobId] = useState<string | null>(null);
  const [mode, setMode] = useState("GENERATE");
  const [points, setPoints] = useState<Point[]>([]);
  const [live, setLive] = useState<Record<string, any>>({});
  const [result, setResult] = useState<Record<string, any> | null>(null);
  const abort = useRef<AbortController | null>(null);

  const running = jobs.data?.find((j) => RUNNING.includes(j.status));
  const watched = jobId ?? running?.id ?? null;

  useEffect(() => {
    if (!watched) return;
    const controller = new AbortController();
    abort.current = controller;
    setPoints([]);
    setLive({});
    setResult(null);
    streamEvents(
      `/solver/jobs/${watched}/events`,
      (event, data) => {
        if (event === "progress") {
          setLive((l) => ({ ...l, ...data }));
          if (typeof data.objective === "number") {
            setPoints((p) => [
              ...p,
              { elapsed: data.elapsed as number, score: data.objective as number, bound: (data.bound as number) ?? null },
            ]);
          }
        } else {
          setResult(event === "infeasible" ? { ...data, status: "INFEASIBLE" } : data);
          client.invalidateQueries({ queryKey: ["jobs"] });
          client.invalidateQueries({ queryKey: ["versions"] });
        }
      },
      controller.signal,
    ).catch((e) => !controller.signal.aborted && toastError(e));
    return () => controller.abort();
  }, [watched, client]);

  const launch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const response = await api.post<{ job_id: string }>("/solver/jobs", {
        kind: mode,
        term_id: term!.id,
        profile_id: form.get("profile") || null,
        promotion_ids: form.getAll("promotions").length ? form.getAll("promotions") : null,
        base_version_id: form.get("base") || null,
        time_limit_s: Number(form.get("time")) || null,
        lock_pinned: form.get("lock") === "on",
      });
      setJobId(response.job_id);
      await client.invalidateQueries({ queryKey: ["jobs"] });
    } catch (e) {
      toastError(e);
    }
  };

  if (loading) return <Skeleton />;
  if (!term) return <Empty action />;
  const busy = !!watched && !result;
  const findings: Finding[] = result?.core ?? [];

  return (
    <>
      <PageHeader title={t("generate.title")} />
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <form onSubmit={launch} className="card space-y-3 p-4">
          <Field label={t("generate.mode")}>
            <select className="input" value={mode} onChange={(e) => setMode(e.target.value)}>
              {["GENERATE", "REOPTIMIZE", "DIAGNOSE"].map((m) => (
                <option key={m} value={m}>
                  {t(`generate.${m}`)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("generate.profile")}>
            <select
              className="input"
              name="profile"
              key={profiles.data?.length}
              defaultValue={profiles.data?.find((p) => p.is_default)?.id}
            >
              {profiles.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("generate.promotions")}>
            <select className="input" name="promotions" multiple size={8}>
              {promotions.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.code}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("generate.base")}>
            <select className="input" name="base" required={mode === "REOPTIMIZE"}>
              <option value="">{t("generate.none")}</option>
              {versions.data?.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("generate.timeLimit")}>
            <input className="input" type="number" name="time" min={5} max={3600} defaultValue={90} />
          </Field>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="lock" defaultChecked className="accent-primary" /> {t("generate.lockPinned")}
          </label>
          <button className="btn btn-primary w-full" disabled={busy || !!running}>
            {t("generate.launch")}
          </button>
        </form>

        <div className="min-w-0 space-y-4">
          {watched && (
            <section className="card p-4" aria-live="polite">
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <Badge tone={jobTone(result?.status ?? "RUNNING")}>{t(`status.${result?.status ?? "RUNNING"}`)}</Badge>
                {live.phase && (
                  <span>
                    {t("generate.phase")} <b>{live.phase}</b>
                  </span>
                )}
                {live.solutions != null && (
                  <span className="text-muted">
                    {live.solutions} {t("generate.solutions")}
                  </span>
                )}
                {live.objective != null && (
                  <span>
                    {t("generate.bestScore")} <b className="font-mono">{Math.round(live.objective)}</b>
                  </span>
                )}
                {live.elapsed != null && <span className="font-mono text-muted">{Math.round(live.elapsed)} s</span>}
                {busy && (
                  <button className="btn btn-danger ms-auto" onClick={() => api.post(`/solver/jobs/${watched}/cancel`).catch(toastError)}>
                    {t("generate.stop")}
                  </button>
                )}
              </div>
              <div className="h-56">
                <ResponsiveContainer>
                  <LineChart data={points}>
                    <XAxis dataKey="elapsed" type="number" unit=" s" stroke="currentColor" fontSize={11} />
                    <YAxis stroke="currentColor" fontSize={11} width={70} domain={[0, "auto"]} />
                    <Tooltip contentStyle={{ background: "rgb(var(--card))", borderColor: "rgb(var(--line))" }} />
                    <Line dataKey="score" name={t("generate.bestScore")} stroke="#3b6fd8" dot={false} isAnimationActive={false} />
                    <Line
                      dataKey="bound"
                      name={t("generate.bound")}
                      stroke="#e07a2f"
                      strokeDasharray="4 4"
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              {result?.version_id && (
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <span>
                    {t("versions.score")} <b className="font-mono">{result.score}</b> · {t("versions.conflicts")}{" "}
                    <b>{result.hard_violations}</b>
                  </span>
                  <Link className="btn btn-primary" to={`/simulator/${result.version_id}`}>
                    {t("generate.openSimulator")}
                  </Link>
                  <Link className="btn" to="/versions">
                    {t("versions.compare")}
                  </Link>
                </div>
              )}
              {result && !result.version_id && result.message && <p className="mt-3">{result.message}</p>}
              {findings.length > 0 && (
                <div className="mt-3 rounded border border-bad/40 bg-bad/5 p-3">
                  <h3 className="font-semibold text-bad">{t("generate.diagnosis")}</h3>
                  {findings.map((f) => (
                    <div key={f.message_fr} className="mt-2">
                      <p>{f.message_fr}</p>
                      {f.actions_fr.length > 0 && (
                        <ul className="list-disc ps-5 text-muted">
                          {f.actions_fr.map((a) => (
                            <li key={a}>{a}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {!!precheck.data?.length && (
            <section className="card p-4">
              <h2 className="mb-2 font-semibold">{t("generate.precheck")}</h2>
              <ul className="space-y-1">
                {precheck.data.map((f) => (
                  <li key={f.message_fr} className="flex gap-2">
                    <Badge tone={f.severity === "ERROR" ? "bad" : "warn"}>{f.code}</Badge> {f.message_fr}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="card p-4">
            <h2 className="mb-2 font-semibold">{t("generate.history")}</h2>
            <table className="table">
              <tbody>
                {jobs.data?.map((j) => (
                  <tr key={j.id}>
                    <td>{new Date(j.created_at).toLocaleString("fr-FR")}</td>
                    <td>{t(`generate.${j.kind}`)}</td>
                    <td>
                      <Badge tone={jobTone(j.status)}>{t(`status.${j.status}`)}</Badge>
                    </td>
                    <td className="font-mono">{j.result_summary?.score}</td>
                    <td>
                      {j.version_id && (
                        <Link className="text-primary underline" to={`/simulator/${j.version_id}`}>
                          {t("common.open")}
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      </div>
    </>
  );
}
