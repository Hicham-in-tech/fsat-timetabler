import { useState, type FormEvent } from "react";
import { useList } from "@/api/hooks";
import type { Row } from "@/api/types";
import { Field } from "@/components/ui";
import { t } from "@/lib/i18n";
import { formatTime, parseTime } from "@/lib/time";
import type { FieldDef } from "./resources";

function useOptions(field: FieldDef, current: Record<string, unknown>): [string, string][] {
  const rows = useList(field.source?.resource ?? "room-types").data;
  const modules = useList("modules").data;
  if (!field.source) return field.options ?? [];
  let list: Row[] = rows ?? [];
  // An audience is made of groups of the chosen module's promotion.
  if (field.key === "audience_ids") {
    const promotion = modules?.find((m) => m.id === current.module_id)?.promotion_id;
    list = list.filter((g) => g.promotion_id === promotion);
  }
  return list.map((r) => [r.id, field.source!.label(r)]);
}

function Input({ field, values, set }: { field: FieldDef; values: Record<string, any>; set: (value: unknown) => void }) {
  const options = useOptions(field, values);
  const value = values[field.key];
  const common = { className: "input", required: field.required, "aria-label": field.label };
  switch (field.type) {
    case "bool":
      return <input type="checkbox" className="h-4 w-4 accent-primary" checked={!!value} onChange={(e) => set(e.target.checked)} />;
    case "number":
      return (
        <input {...common} type="number" value={value ?? ""} onChange={(e) => set(e.target.value === "" ? null : Number(e.target.value))} />
      );
    case "time":
      return (
        <input
          {...common}
          placeholder="08:00"
          defaultValue={value != null ? formatTime(value) : ""}
          onChange={(e) => set(parseTime(e.target.value))}
          pattern="\d{1,2}[h:H](\d{2})?"
        />
      );
    case "color":
      return <input type="color" className="h-9 w-20" value={value ?? "#64748b"} onChange={(e) => set(e.target.value)} />;
    case "tags":
      return (
        <input
          {...common}
          defaultValue={(value ?? []).join(";")}
          onChange={(e) =>
            set(
              e.target.value
                .split(";")
                .map((x) => x.trim())
                .filter(Boolean),
            )
          }
        />
      );
    case "select":
      return (
        <select {...common} value={value ?? ""} onChange={(e) => set(e.target.value || null)}>
          <option value="">—</option>
          {options.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      );
    case "multi":
      return (
        <select
          {...common}
          multiple
          size={Math.min(8, Math.max(3, options.length))}
          value={value ?? []}
          onChange={(e) => set(Array.from(e.target.selectedOptions, (o) => o.value))}
        >
          {options.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      );
    default:
      return (
        <input {...common} value={value ?? ""} onChange={(e) => set(e.target.value === "" && !field.required ? null : e.target.value)} />
      );
  }
}

export default function ResourceForm({
  fields,
  initial,
  onSubmit,
  onDelete,
}: {
  fields: FieldDef[];
  initial: Record<string, unknown>;
  onSubmit: (values: Record<string, unknown>) => Promise<void>;
  onDelete?: () => void;
}) {
  const [values, setValues] = useState<Record<string, any>>(initial);
  const [changed, setChanged] = useState<Set<string>>(new Set(Object.keys(initial)));
  const [busy, setBusy] = useState(false);
  const editable = fields.filter((f) => !f.tableOnly);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      // Only the editable fields that have a value or were touched are sent.
      const payload = Object.fromEntries(editable.filter((f) => changed.has(f.key)).map((f) => [f.key, values[f.key]]));
      await onSubmit(payload);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3">
      {editable.map((field) => (
        <Field key={field.key} label={field.label + (field.required ? " *" : "")}>
          <Input
            field={field}
            values={values}
            set={(value) => {
              setValues((v) => ({ ...v, [field.key]: value }));
              setChanged((c) => new Set(c).add(field.key));
            }}
          />
        </Field>
      ))}
      <div className="flex justify-between pt-2">
        {onDelete ? (
          <button type="button" className="btn btn-danger" onClick={onDelete}>
            {t("common.delete")}
          </button>
        ) : (
          <span />
        )}
        <button className="btn btn-primary" disabled={busy}>
          {t("common.save")}
        </button>
      </div>
    </form>
  );
}
