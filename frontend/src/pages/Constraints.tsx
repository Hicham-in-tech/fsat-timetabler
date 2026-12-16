import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import { useTerm } from "@/api/hooks";
import { Badge, PageHeader, Skeleton } from "@/components/ui";
import { t } from "@/lib/i18n";
import { toastError, useApp } from "@/stores/app";

interface Schema {
  properties?: Record<string, { type?: string; title?: string; pattern?: string }>;
}
interface Entry {
  code: string;
  name_fr: string;
  description_fr: string;
  allowed_modes: string[];
  default_weight: number;
  params_schema: Schema;
}
interface Config {
  constraint_code: string;
  enabled: boolean;
  mode: "HARD" | "SOFT";
  weight: number;
  params: Record<string, any>;
}
interface Profile {
  id: string;
  name: string;
  is_default: boolean;
}

// Logarithmic weight slider: 0..100 -> 1..10 000.
const toWeight = (slider: number) => Math.round(10 ** (slider / 25));
const toSlider = (weight: number) => Math.round(Math.log10(Math.max(1, weight)) * 25);
const tier = (w: number) => (w >= 10000 ? "P1" : w >= 1000 ? "P2" : w >= 100 ? "P3" : w >= 10 ? "P4" : "P5");

export default function Constraints() {
  const client = useQueryClient();
  const toast = useApp((s) => s.toast);
  const { term } = useTerm();
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: () => api.get<Entry[]>("/constraints/catalog") });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => api.get<Profile[]>("/constraint-profiles") });
  const [profileId, setProfileId] = useState("");
  const current = profiles.data?.find((p) => p.id === profileId) ?? profiles.data?.find((p) => p.is_default);
  const config = useQuery({
    queryKey: ["configs", current?.id],
    queryFn: () => api.get<{ configs: Config[]; settings: Record<string, number> }>(`/constraint-profiles/${current!.id}/configs`),
    enabled: !!current,
  });
  const precheck = useQuery({
    queryKey: ["precheck", term?.id, current?.id, config.dataUpdatedAt],
    queryFn: () =>
      api.get<{ severity: string; code: string; message_fr: string }[]>(`/terms/${term!.id}/precheck?profile_id=${current!.id}`),
    enabled: !!term && !!current,
  });
  const [draft, setDraft] = useState<Config[]>([]);
  const [settings, setSettings] = useState<Record<string, number>>({});
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (config.data) {
      setDraft(config.data.configs);
      setSettings(config.data.settings);
      setDirty(false);
    }
  }, [config.data]);

  const change = (code: string, patch: Partial<Config>) => {
    setDraft((d) => d.map((c) => (c.constraint_code === code ? { ...c, ...patch } : c)));
    setDirty(true);
  };

  const save = async () => {
    try {
      await api.put(`/constraint-profiles/${current!.id}/configs`, { configs: draft, settings });
      toast(t("common.saved"));
      await client.invalidateQueries({ queryKey: ["configs"] });
    } catch (e) {
      toastError(e);
    }
  };

  const duplicate = async () => {
    const name = window.prompt(t("constraints.newName"));
    if (!name) return;
    try {
      const created = await api.post<Profile>(`/constraint-profiles/${current!.id}/duplicate`, { name });
      await client.invalidateQueries({ queryKey: ["profiles"] });
      setProfileId(created.id);
    } catch (e) {
      toastError(e);
    }
  };

  if (!catalog.data || !config.data) return <Skeleton rows={10} />;
  const byCode = new Map(draft.map((c) => [c.constraint_code, c]));

  const card = (entry: Entry) => {
    const c = byCode.get(entry.code);
    if (!c) return null;
    const warnings = (precheck.data ?? []).filter((f) => f.code === entry.code);
    return (
      <article key={entry.code} className={clsx("card p-3", !c.enabled && "opacity-60")}>
        <div className="flex items-start justify-between gap-2">
          <h3 className="font-medium">
            <span className="me-2 font-mono text-xs text-muted">{entry.code}</span>
            {entry.name_fr}
          </h3>
          <label className="flex shrink-0 items-center gap-1 text-xs">
            <input
              type="checkbox"
              className="accent-primary"
              checked={c.enabled}
              onChange={(e) => change(entry.code, { enabled: e.target.checked })}
            />
            {t("constraints.enabled")}
          </label>
        </div>
        <p className="mt-1 text-xs text-muted">{entry.description_fr}</p>
        <div className="mt-2 flex flex-wrap items-center gap-3">
          {entry.allowed_modes.length > 1 ? (
            <select
              className="input !w-auto"
              aria-label="Mode"
              value={c.mode}
              onChange={(e) => change(entry.code, { mode: e.target.value as Config["mode"] })}
            >
              <option value="HARD">{t("constraints.modeHard")}</option>
              <option value="SOFT">{t("constraints.modeSoft")}</option>
            </select>
          ) : (
            <Badge tone={c.mode === "HARD" ? "bad" : "info"}>
              {c.mode === "HARD" ? t("constraints.modeHard") : t("constraints.modeSoft")}
            </Badge>
          )}
          {c.mode === "SOFT" && entry.default_weight > 0 && (
            <label className="flex flex-1 items-center gap-2">
              <span className="text-xs">{t("constraints.weight")}</span>
              <input
                type="range"
                min={0}
                max={100}
                value={toSlider(c.weight)}
                onChange={(e) => change(entry.code, { weight: toWeight(Number(e.target.value)) })}
                className="flex-1 accent-primary"
              />
              <span className="w-24 text-end font-mono text-xs">
                {c.weight} · {tier(c.weight)}
              </span>
            </label>
          )}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {Object.entries(entry.params_schema.properties ?? {}).map(([key, schema]) => {
            const value = c.params[key];
            const set = (v: unknown) => change(entry.code, { params: { ...c.params, [key]: v } });
            if (schema.type === "boolean")
              return (
                <label key={key} className="col-span-2 flex items-center gap-2 text-xs">
                  <input type="checkbox" className="accent-primary" checked={!!value} onChange={(e) => set(e.target.checked)} />{" "}
                  {schema.title ?? key}
                </label>
              );
            if (schema.type === "array")
              return (
                <label key={key} className="col-span-2">
                  <span className="label">{schema.title} (JSON)</span>
                  <input
                    className="input font-mono text-xs"
                    defaultValue={JSON.stringify(value)}
                    onBlur={(e) => {
                      try {
                        set(JSON.parse(e.target.value));
                      } catch {
                        toastError(new Error("JSON invalide"));
                      }
                    }}
                  />
                </label>
              );
            if (key === "scope")
              return (
                <label key={key}>
                  <span className="label">{schema.title}</span>
                  <select className="input" value={value} onChange={(e) => set(e.target.value)}>
                    <option value="all_sessions">Toutes les séances</option>
                    <option value="cm_only">Cours magistraux seulement</option>
                    <option value="modules_with_debt">Modules avec redoublants</option>
                  </select>
                </label>
              );
            return (
              <label key={key}>
                <span className="label">{schema.title ?? key}</span>
                <input className="input" type="number" min={0} value={value} onChange={(e) => set(Number(e.target.value))} />
              </label>
            );
          })}
        </div>
        {warnings.map((w) => (
          <p key={w.message_fr} className={clsx("mt-2 rounded p-2 text-xs", w.severity === "ERROR" ? "bg-bad/10 text-bad" : "bg-warn/10")}>
            ⚠ {w.message_fr}
          </p>
        ))}
        {entry.code === "H13" && c.mode === "HARD" && c.params.scope === "all_sessions" && (
          <p className="mt-2 rounded bg-warn/10 p-2 text-xs">⚠ {t("constraints.h13warning")}</p>
        )}
      </article>
    );
  };

  const group = (mode: "HARD" | "SOFT") => catalog.data!.filter((e) => e.code.startsWith(mode === "HARD" ? "H" : "S"));

  return (
    <>
      <PageHeader title={t("constraints.title")}>
        <select
          className="input !w-auto"
          aria-label={t("generate.profile")}
          value={current?.id}
          onChange={(e) => setProfileId(e.target.value)}
        >
          {profiles.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <button className="btn" onClick={duplicate}>
          <Copy size={14} /> {t("constraints.duplicate")}
        </button>
        <button className="btn btn-primary" onClick={save} disabled={!dirty}>
          {t("common.save")}
        </button>
      </PageHeader>

      <section className="card mb-4 p-3">
        <h2 className="mb-2 font-semibold">{t("constraints.solver")}</h2>
        <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
          {Object.entries(settings).map(([key, value]) => (
            <label key={key}>
              <span className="label font-mono">{key}</span>
              <input
                className="input"
                type="number"
                step={key === "optimality_gap" ? 0.01 : 1}
                value={value}
                onChange={(e) => {
                  setSettings((s) => ({ ...s, [key]: Number(e.target.value) }));
                  setDirty(true);
                }}
              />
            </label>
          ))}
        </div>
      </section>

      {(["HARD", "SOFT"] as const).map((mode) => (
        <section key={mode} className="mb-6">
          <h2 className="mb-2 font-semibold">{t(mode === "HARD" ? "constraints.hard" : "constraints.soft")}</h2>
          <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-3">{group(mode).map(card)}</div>
        </section>
      ))}
    </>
  );
}
