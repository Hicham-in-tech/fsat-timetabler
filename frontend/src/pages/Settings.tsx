import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, download } from "@/api/client";
import { useList } from "@/api/hooks";
import type { Row } from "@/api/types";
import { Field, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { formatTime } from "@/lib/time";
import { toastError, useApp } from "@/stores/app";

export default function Settings() {
  const establishments = useList("establishments");
  const terms = useList("terms");
  const grids = useList("time-grids");
  const audit = useQuery({
    queryKey: ["audit"],
    queryFn: () => api.get<{ id: string; at: string; user: string; entity: string; action: string }[]>("/audit?size=50"),
  });
  const client = useQueryClient();
  const toast = useApp((s) => s.toast);

  const run = async (action: () => Promise<unknown>) => {
    try {
      await action();
      toast(t("common.saved"));
      await client.invalidateQueries();
      return true;
    } catch (e) {
      toastError(e);
      return false;
    }
  };

  const restore = (file: File) => {
    if (!window.confirm(t("settings.restoreConfirm"))) return;
    const body = new FormData();
    body.append("file", file);
    run(() => api.post("/restore", body));
  };

  const password = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    if (await run(() => api.post("/auth/password", { current_password: form.get("current"), new_password: form.get("next") })))
      element.reset();
  };

  const establishment = establishments.data?.[0];
  if (!establishment) return <Skeleton />;

  return (
    <>
      <PageHeader title={t("nav.settings")} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Establishment key={establishment.id} row={establishment} onSave={(body) => run(() => api.put("/settings/establishment", body))} />

        <section className="card space-y-3 p-4">
          <h2 className="font-semibold">{t("settings.terms")}</h2>
          {terms.data?.map((term) => (
            <Term key={term.id} row={term} onSave={(body) => run(() => api.patch(`/terms/${term.id}`, body))} />
          ))}
        </section>

        <section className="card p-4">
          <h2 className="mb-2 font-semibold">{t("settings.grids")}</h2>
          {grids.data?.map((grid) => (
            <div key={grid.id} className="mb-3">
              <h3 className="font-medium">{grid.name}</h3>
              <div className="flex flex-wrap gap-1">
                {grid.slots.map((s: Row) => (
                  <span key={s.id} className={`rounded border border-line px-2 py-0.5 font-mono text-xs ${s.is_midday ? "bg-bad/10" : ""}`}>
                    {formatTime(s.start_minute)}–{formatTime(s.end_minute)}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </section>

        <section className="card space-y-3 p-4">
          <h2 className="font-semibold">{t("settings.backup")}</h2>
          <button className="btn" onClick={() => download("/backup", "sauvegarde.fsat.json").catch(toastError)}>
            {t("settings.backupDownload")}
          </button>
          <Field label={t("settings.restore")}>
            <input type="file" accept=".json" onChange={(e) => e.target.files?.[0] && restore(e.target.files[0])} />
          </Field>
          <form onSubmit={password} className="space-y-2 border-t border-line pt-3">
            <h2 className="font-semibold">{t("settings.password")}</h2>
            <Field label={t("settings.currentPassword")}>
              <input className="input" type="password" name="current" autoComplete="current-password" required />
            </Field>
            <Field label={t("settings.newPassword")}>
              <input className="input" type="password" name="next" autoComplete="new-password" minLength={8} required />
            </Field>
            <button className="btn">{t("common.save")}</button>
          </form>
        </section>

        <section className="card p-4 lg:col-span-2">
          <h2 className="mb-2 font-semibold">{t("settings.audit")}</h2>
          <div className="max-h-72 overflow-auto">
            <table className="table">
              <tbody>
                {audit.data?.map((a) => (
                  <tr key={a.id}>
                    <td className="font-mono text-xs">{new Date(a.at).toLocaleString("fr-FR")}</td>
                    <td>{a.user}</td>
                    <td>{a.action}</td>
                    <td className="text-muted">{a.entity}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}

function Establishment({ row, onSave }: { row: Row; onSave: (body: unknown) => void }) {
  const [name, setName] = useState<string>(row.name);
  const [lines, setLines] = useState<string>(row.header_lines.join("\n"));
  return (
    <section className="card space-y-3 p-4">
      <h2 className="font-semibold">{t("settings.establishment")}</h2>
      <Field label={t("settings.name")}>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label={t("settings.header")}>
        <textarea className="input" rows={4} value={lines} onChange={(e) => setLines(e.target.value)} dir="auto" />
      </Field>
      <button className="btn btn-primary" onClick={() => onSave({ name, header_lines: lines.split("\n").filter(Boolean) })}>
        {t("common.save")}
      </button>
    </section>
  );
}

function Term({ row, onSave }: { row: Row; onSave: (body: unknown) => void }) {
  const [start, setStart] = useState<string>(row.start_date ?? "");
  const [end, setEnd] = useState<string>(row.end_date ?? "");
  const [holidays, setHolidays] = useState(JSON.stringify(row.holidays ?? []));
  const save = () => {
    try {
      onSave({ start_date: start || null, end_date: end || null, holidays: JSON.parse(holidays) });
    } catch {
      toastError(new Error("JSON invalide"));
    }
  };
  return (
    <div className="space-y-2 border-t border-line pt-2">
      <b>{row.label}</b>
      <div className="grid grid-cols-2 gap-2">
        <Field label={t("settings.start")}>
          <input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label={t("settings.end")}>
          <input className="input" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        </Field>
      </div>
      <Field label={t("settings.holidays")}>
        <textarea className="input font-mono text-xs" rows={3} value={holidays} onChange={(e) => setHolidays(e.target.value)} />
      </Field>
      <button className="btn" onClick={save}>
        {t("common.save")}
      </button>
    </div>
  );
}
