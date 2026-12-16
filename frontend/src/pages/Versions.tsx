import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useState } from "react";
import { api } from "@/api/client";
import { useTerm, useVersions } from "@/api/hooks";
import type { SessionView, Version } from "@/api/types";
import { Badge, Empty, NoVersion, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { formatTime } from "@/lib/time";
import { toastError, useApp } from "@/stores/app";

interface Change {
  from: SessionView;
  to: SessionView;
  session: SessionView;
}
interface Comparison {
  a: Version;
  b: Version;
  moved: Change[];
  room_changed: Change[];
  delta: number;
}

const where = (s: SessionView) => `${t(`days.${s.day}`)} ${formatTime(s.start!)} · ${s.room ?? "—"}`;

export default function Versions() {
  const { term, loading } = useTerm();
  const versions = useVersions(term?.id);
  const client = useQueryClient();
  const toast = useApp((s) => s.toast);
  const [selected, setSelected] = useState<string[]>([]);
  const comparison = useQuery({
    queryKey: ["compare", ...selected],
    queryFn: () => api.get<Comparison>(`/versions/compare?a=${selected[0]}&b=${selected[1]}`),
    enabled: selected.length === 2,
  });

  const run = async (action: () => Promise<unknown>) => {
    try {
      await action();
      toast(t("common.saved"));
      await client.invalidateQueries();
    } catch (e) {
      toastError(e);
    }
  };

  const clone = (v: Version) => {
    const name = window.prompt(t("versions.clone"), `${v.name} (copie)`);
    if (name) run(() => api.post(`/versions/${v.id}/clone`, { name, status: "DRAFT" }));
  };
  const create = () => {
    const name = window.prompt(t("versions.name"));
    if (name) run(() => api.post("/versions", { term_id: term!.id, name }));
  };

  if (loading || versions.isLoading) return <Skeleton />;
  if (!term) return <Empty action />;

  return (
    <>
      <PageHeader title={t("nav.versions")}>
        <button className="btn" onClick={create}>
          {t("versions.new")}
        </button>
      </PageHeader>
      {!versions.data?.length ? (
        <NoVersion />
      ) : (
        <div className="card overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th aria-label={t("versions.compare")} />
                {["name", "status", "score", "conflicts", "author", "date"].map((k) => (
                  <th key={k}>{t(`versions.${k}`)}</th>
                ))}
                <th />
              </tr>
            </thead>
            <tbody>
              {versions.data.map((v) => (
                <tr key={v.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`${t("versions.compare")} ${v.name}`}
                      checked={selected.includes(v.id)}
                      onChange={(e) => setSelected((s) => (e.target.checked ? [...s, v.id].slice(-2) : s.filter((id) => id !== v.id)))}
                    />
                  </td>
                  <td>
                    <Link className="font-medium text-primary" to={`/simulator/${v.id}`}>
                      {v.name}
                    </Link>
                  </td>
                  <td>
                    <Badge tone={v.status === "PUBLISHED" ? "ok" : v.status === "ARCHIVED" ? "muted" : "info"}>
                      {t(`status.${v.status}`)}
                    </Badge>
                  </td>
                  <td className="font-mono">{v.soft_penalty}</td>
                  <td>
                    <Badge tone={v.hard_violations || v.unplaced ? "bad" : "ok"}>
                      {v.hard_violations}
                      {v.unplaced > 0 && ` · ${v.unplaced} ${t("simulator.unplaced").toLowerCase()}`}
                    </Badge>
                  </td>
                  <td className="text-muted">{v.created_by}</td>
                  <td className="text-muted">{new Date(v.created_at).toLocaleString("fr-FR")}</td>
                  <td>
                    <div className="flex justify-end gap-1">
                      <button className="btn" onClick={() => clone(v)}>
                        {t("versions.clone")}
                      </button>
                      {v.status !== "PUBLISHED" && (
                        <>
                          <button className="btn btn-primary" onClick={() => run(() => api.post(`/versions/${v.id}/publish`))}>
                            {t("versions.publish")}
                          </button>
                          <button
                            className="btn"
                            onClick={() => window.confirm(t("common.confirmDelete")) && run(() => api.delete(`/versions/${v.id}`))}
                          >
                            {t("common.delete")}
                          </button>
                        </>
                      )}
                      {v.status === "PUBLISHED" && (
                        <button className="btn" onClick={() => run(() => api.patch(`/versions/${v.id}`, { status: "ARCHIVED" }))}>
                          {t("versions.archive")}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!!versions.data?.length && <p className="mt-2 text-xs text-muted">{t("versions.compareHint")}</p>}

      {comparison.data && selected.length === 2 && (
        <section className="card mt-4 p-4">
          <h2 className="mb-2 font-semibold">
            {comparison.data.a.name} → {comparison.data.b.name}
          </h2>
          <p className="mb-3">
            {t("versions.delta")} :{" "}
            <b className="font-mono">
              {comparison.data.delta > 0 ? "+" : ""}
              {comparison.data.delta}
            </b>{" "}
            · {t("versions.moved")} : <b>{comparison.data.moved.length}</b> · {t("versions.roomChanged")} :{" "}
            <b>{comparison.data.room_changed.length}</b>
          </p>
          <table className="table">
            <tbody>
              {[...comparison.data.moved, ...comparison.data.room_changed].map((c) => (
                <tr key={c.session.session_id}>
                  <td>{c.session.promotions.join("/")}</td>
                  <td>{c.session.label}</td>
                  <td className="text-muted line-through">{where(c.from)}</td>
                  <td>{where(c.to)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}
