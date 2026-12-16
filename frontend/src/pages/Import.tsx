import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Download, UploadCloud } from "lucide-react";
import { useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { api, download } from "@/api/client";
import { Badge, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { toastError, useApp } from "@/stores/app";

interface Batch {
  id: string;
  kind: string;
  term_id: string | null;
  filename: string;
  status: string;
  stats: {
    errors: number;
    warnings: number;
    diff: Record<string, { created: number; updated: number; absent: number }>;
    result?: Record<string, unknown>;
  };
}
interface Issue {
  sheet: string;
  row: number | null;
  column: string | null;
  severity: "ERROR" | "WARNING";
  message_fr: string;
  value: string | null;
  suggestion: string | null;
}

const KINDS = ["TEMPLATE", "POLE_DASHBOARD", "OBSERVED_TIMETABLE"];

export default function Import() {
  const [kind, setKind] = useState("TEMPLATE");
  const [mode, setMode] = useState("MERGE");
  const [batch, setBatch] = useState<Batch | null>(null);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [severity, setSeverity] = useState("");
  const client = useQueryClient();
  const setTerm = useApp((s) => s.setTerm);

  const step = busy ? 2 : !batch ? 1 : batch.status === "COMMITTED" ? 4 : 3;

  const upload = async (file: File) => {
    setBusy(true);
    setBatch(null);
    try {
      const body = new FormData();
      body.append("file", file);
      body.append("kind", kind);
      const result = await api.post<Batch>("/imports", body);
      setIssues(await api.get<Issue[]>(`/imports/${result.id}/issues`));
      setBatch(result);
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  const commit = async () => {
    setBusy(true);
    try {
      const result = await api.post<Batch>(`/imports/${batch!.id}/commit`, { mode });
      setIssues(await api.get<Issue[]>(`/imports/${result.id}/issues`));
      setBatch(result);
      await client.invalidateQueries();
      // A new semester must become the selected one, or the next generation would redo the old one.
      if (result.term_id) setTerm(result.term_id);
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    if (batch && batch.status !== "COMMITTED") await api.delete(`/imports/${batch.id}`).catch(() => {});
    setBatch(null);
    setIssues([]);
  };

  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files[0];
    if (file) upload(file);
  };

  const shown = issues.filter((i) => !severity || i.severity === severity);

  return (
    <>
      <PageHeader title={t("nav.import")}>
        <button className="btn" onClick={() => download("/imports/template", "modele.xlsx").catch(toastError)}>
          <Download size={14} /> {t("import.template")}
        </button>
      </PageHeader>

      <ol className="mb-4 flex gap-2">
        {[1, 2, 3, 4].map((n) => (
          <li key={n} className={clsx("card flex-1 px-3 py-2", step === n ? "border-primary font-medium text-primary" : "text-muted")}>
            {n}. {t(`import.step${n}`)}
          </li>
        ))}
      </ol>

      {!batch && !busy && (
        <div className="card space-y-3 p-4">
          <fieldset className="flex flex-wrap gap-4">
            <legend className="label">{t("import.kind")}</legend>
            {KINDS.map((k) => (
              <label key={k} className="flex items-center gap-2">
                <input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} /> {t(`import.${k}`)}
              </label>
            ))}
          </fieldset>
          <label
            onDragOver={(e) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={drop}
            className={clsx(
              "flex cursor-pointer flex-col items-center gap-2 rounded border-2 border-dashed p-12 text-muted",
              over ? "border-primary bg-primary/5" : "border-line",
            )}
          >
            <UploadCloud size={32} aria-hidden />
            {t("import.drop")}
            <input
              type="file"
              accept=".xlsx,.csv"
              className="sr-only"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) upload(file);
                e.target.value = "";
              }}
            />
          </label>
        </div>
      )}

      {busy && <Skeleton rows={6} />}

      {batch && !busy && (
        <div className="space-y-4">
          <div className="card flex flex-wrap items-center gap-3 p-3">
            <strong>{batch.filename}</strong>
            <Badge tone={batch.stats.errors ? "bad" : "ok"}>
              {batch.stats.errors} {t("import.errors")}
            </Badge>
            <Badge tone={batch.stats.warnings ? "warn" : "muted"}>
              {batch.stats.warnings} {t("import.warnings")}
            </Badge>
            {batch.status === "COMMITTED" && <Badge tone="ok">{t("import.done")}</Badge>}
            {batch.status === "COMMITTED" && (
              <Link className="btn btn-accent" to="/generate">
                {t("generate.title")}
              </Link>
            )}
            {batch.status === "INVALID" && <span className="text-bad">{t("import.blocked")}</span>}
            <button className="btn ms-auto" onClick={reset}>
              {t("import.restart")}
            </button>
          </div>

          {batch.status !== "COMMITTED" && (
            <div className="card p-3">
              <table className="table">
                <thead>
                  <tr>
                    <th />
                    <th>+ {t("import.created")}</th>
                    <th>~ {t("import.updated")}</th>
                    <th>− {t("import.absent")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(batch.stats.diff).map(([entity, d]) => (
                    <tr key={entity}>
                      <td>{entity}</td>
                      <td className="text-ok">{d.created}</td>
                      <td>{d.updated}</td>
                      <td className="text-muted">{d.absent}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="mt-3 flex flex-wrap items-center justify-end gap-3">
                {batch.kind === "TEMPLATE" && (
                  <label className="flex items-center gap-2">
                    {t("import.mode")}
                    <select className="input !w-auto" value={mode} onChange={(e) => setMode(e.target.value)}>
                      <option value="MERGE">{t("import.MERGE")}</option>
                      <option value="REPLACE">{t("import.REPLACE")}</option>
                    </select>
                  </label>
                )}
                <button className="btn btn-primary" disabled={batch.status !== "READY"} onClick={commit}>
                  {t("import.commit")}
                </button>
              </div>
            </div>
          )}

          {issues.length > 0 && (
            <div className="card overflow-x-auto p-3">
              <select
                className="input mb-2 !w-auto"
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
                aria-label={t("import.severity")}
              >
                <option value="">{t("import.severity")}</option>
                <option value="ERROR">{t("import.errors")}</option>
                <option value="WARNING">{t("import.warnings")}</option>
              </select>
              <table className="table">
                <thead>
                  <tr>
                    {["severity", "sheet", "row", "column", "message", "suggestion"].map((k) => (
                      <th key={k}>{t(`import.${k}`)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown.slice(0, 300).map((i, n) => (
                    <tr key={n}>
                      <td>
                        <Badge tone={i.severity === "ERROR" ? "bad" : "warn"}>{i.severity === "ERROR" ? "✕ Erreur" : "⚠ Avert."}</Badge>
                      </td>
                      <td>{i.sheet}</td>
                      <td className="font-mono">{i.row}</td>
                      <td className="font-mono">{i.column}</td>
                      <td>
                        {i.message_fr}
                        {i.value && <span className="ms-2 rounded bg-bad/10 px-1 font-mono text-xs">{i.value}</span>}
                      </td>
                      <td className="font-mono">{i.suggestion}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </>
  );
}
