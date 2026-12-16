import clsx from "clsx";
import { FileSpreadsheet, FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { api, download } from "@/api/client";
import { useList, useTerm, useVersions } from "@/api/hooks";
import { Empty, Field, NoVersion, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { toastError } from "@/stores/app";

const SCOPES = ["ALL_PROMOTIONS", "PROMOTION", "TEACHER", "ROOM", "POLE_TABLE", "CALENDAR", "QUALITY_REPORT"];
const SELECTABLE: Record<string, [string, string]> = {
  PROMOTION: ["promotions", "code"],
  TEACHER: ["teachers", "display_name"],
  ROOM: ["rooms", "name"],
  CALENDAR: ["promotions", "code"],
};

export default function Exports() {
  const { term, loading } = useTerm();
  const versions = useVersions(term?.id);
  const [format, setFormat] = useState<"PDF" | "XLSX">("PDF");
  const [scope, setScope] = useState("ALL_PROMOTIONS");
  const [versionId, setVersionId] = useState("");
  const [ids, setIds] = useState<string[]>([]);
  const [zip, setZip] = useState(false);
  const [busy, setBusy] = useState(false);
  const [resource, labelKey] = SELECTABLE[scope] ?? ["promotions", "code"];
  const items = useList(resource, resource === "promotions" && term ? `&term_id=${term.id}` : "");
  const version =
    versions.data?.find((v) => v.id === versionId) ?? versions.data?.find((v) => v.status === "PUBLISHED") ?? versions.data?.[0];

  useEffect(() => setIds([]), [scope]);
  useEffect(() => {
    if (scope === "POLE_TABLE") setFormat("XLSX");
  }, [scope]);

  const run = async () => {
    setBusy(true);
    try {
      const created = await api.post<{ export_id: string }>("/exports", {
        version_id: version!.id,
        format,
        scope,
        ids: SELECTABLE[scope] && ids.length ? ids : null,
        zip,
      });
      await download(`/exports/${created.export_id}/download`, "export");
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  };

  if (loading || versions.isLoading) return <Skeleton />;
  if (!version)
    return (
      <>
        <PageHeader title={t("exports.title")} />
        {term ? <NoVersion /> : <Empty action />}
      </>
    );

  return (
    <>
      <PageHeader title={t("exports.title")} />
      <div className="max-w-3xl space-y-4">
        <section className="card p-4">
          <h2 className="mb-2 font-semibold">1. {t("exports.format")}</h2>
          <div className="grid grid-cols-2 gap-3">
            {(["PDF", "XLSX"] as const).map((f) => (
              <button
                key={f}
                aria-pressed={format === f}
                disabled={scope === "POLE_TABLE" && f === "PDF"}
                onClick={() => setFormat(f)}
                className={clsx("card flex items-center gap-3 p-4 disabled:opacity-40", format === f && "border-2 !border-primary")}
              >
                {f === "PDF" ? <FileText /> : <FileSpreadsheet />} <b>{f === "PDF" ? "PDF" : "Excel"}</b>
              </button>
            ))}
          </div>
        </section>

        <section className="card p-4">
          <h2 className="mb-2 font-semibold">2. {t("exports.scope")}</h2>
          <div className="flex flex-wrap gap-4">
            {SCOPES.map((s) => (
              <label key={s} className="flex items-center gap-2">
                <input type="radio" name="scope" checked={scope === s} onChange={() => setScope(s)} /> {t(`exports.${s}`)}
              </label>
            ))}
          </div>
          {SELECTABLE[scope] && (
            <div className="mt-3">
              <label className="mb-2 flex items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={ids.length === items.data?.length && ids.length > 0}
                  onChange={(e) => setIds(e.target.checked ? (items.data ?? []).map((x) => x.id) : [])}
                />
                {t("exports.selectAll")}
              </label>
              <div className="grid max-h-56 grid-cols-2 gap-1 overflow-auto md:grid-cols-4">
                {items.data?.map((item) => (
                  <label key={item.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={ids.includes(item.id)}
                      onChange={(e) => setIds((s) => (e.target.checked ? [...s, item.id] : s.filter((x) => x !== item.id)))}
                    />
                    {item[labelKey]}
                  </label>
                ))}
              </div>
            </div>
          )}
          {!["POLE_TABLE", "QUALITY_REPORT"].includes(scope) && (
            <label className="mt-3 flex items-center gap-2">
              <input type="checkbox" checked={zip} onChange={(e) => setZip(e.target.checked)} /> {t("exports.zip")}
            </label>
          )}
        </section>

        <section className="card p-4">
          <Field label={`3. ${t("exports.version")}`}>
            <select className="input" value={version.id} onChange={(e) => setVersionId(e.target.value)}>
              {versions.data?.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} — {t(`status.${v.status}`)}
                </option>
              ))}
            </select>
          </Field>
          {!["PUBLISHED", "ARCHIVED"].includes(version.status) && <p className="mt-2 rounded bg-warn/10 p-2">⚠ {t("exports.draft")}</p>}
          <button className="btn btn-primary mt-3" onClick={run} disabled={busy}>
            {busy ? t("common.loading") : t("common.download")}
          </button>
        </section>
      </div>
    </>
  );
}
