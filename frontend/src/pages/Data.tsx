import { useQueryClient } from "@tanstack/react-query";
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import clsx from "clsx";
import { Plus, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import { useList, useTerm } from "@/api/hooks";
import type { Row } from "@/api/types";
import { Dialog, Empty, PageHeader, Skeleton } from "@/components/ui";
import ResourceForm from "@/features/data/ResourceForm";
import { RESOURCES, type FieldDef, type ResourceDef } from "@/features/data/resources";
import { t } from "@/lib/i18n";
import { toastError, useApp } from "@/stores/app";

export default function DataPage() {
  const [active, setActive] = useState("promotions");
  const resource = RESOURCES.find((r) => r.id === active)!;
  return (
    <>
      <PageHeader title={t("nav.data")} />
      <div role="tablist" className="mb-3 flex flex-wrap gap-1 border-b border-line">
        {RESOURCES.map((r) => (
          <button
            key={r.id}
            role="tab"
            aria-selected={r.id === active}
            onClick={() => setActive(r.id)}
            className={clsx(
              "-mb-px border-b-2 px-3 py-1.5",
              r.id === active ? "border-primary font-medium text-primary" : "border-transparent text-muted",
            )}
          >
            {t(`data.${r.id}`)}
          </button>
        ))}
      </div>
      <ResourceTable key={active} resource={resource} />
    </>
  );
}

/** Text for one cell, resolving references to their label. */
function useCellText(fields: FieldDef[]) {
  const sources = fields.filter((f) => f.source && !f.show);
  const lookups = new Map<string, Map<string, string>>();
  // A resource has a fixed number of fields, so the hook order is stable for a mounted table.
  for (const field of sources) {
    // eslint-disable-next-line react-hooks/rules-of-hooks
    const rows = useList(field.source!.resource).data ?? [];
    lookups.set(field.key, new Map(rows.map((r) => [r.id, field.source!.label(r)])));
  }
  return (field: FieldDef, row: Row): string => {
    const value = row[field.key];
    if (field.show) return field.show(row) ?? "";
    if (value === null || value === undefined) return "";
    if (field.type === "bool") return value ? t("common.yes") : t("common.no");
    if (field.source) return lookups.get(field.key)?.get(value) ?? "";
    if (field.options) return field.options.find(([id]) => id === value)?.[1] ?? String(value);
    if (Array.isArray(value)) return value.join("; ");
    return String(value);
  };
}

function ResourceTable({ resource }: { resource: ResourceDef }) {
  const { term } = useTerm();
  const params = resource.termParam && term ? `&term_id=${term.id}` : "";
  const query = useList(resource.id, params);
  const client = useQueryClient();
  const toast = useApp((s) => s.toast);
  const [editing, setEditing] = useState<Row | "new" | null>(null);
  const [filter, setFilter] = useState("");
  const text = useCellText(resource.fields);
  const data = query.data ?? [];

  const columns = useMemo<ColumnDef<Row>[]>(
    () =>
      resource.fields
        .filter((f) => !f.formOnly)
        .map((field) => ({
          id: field.key,
          header: field.label,
          accessorFn: (row) => text(field, row),
          cell: (cell) =>
            field.type === "color" ? (
              <span className="inline-flex items-center gap-2 font-mono">
                <span className="h-3 w-3 rounded-full" style={{ background: cell.getValue<string>() }} />
                {cell.getValue<string>()}
              </span>
            ) : (
              cell.getValue<string>()
            ),
          sortingFn: "alphanumeric",
        })),
    // The labels of referenced rows arrive after the first render.
    [resource, text],
  );

  const table = useReactTable({
    data,
    columns,
    state: { globalFilter: filter },
    onGlobalFilterChange: setFilter,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 25 } },
    autoResetPageIndex: false,
  });

  const done = async (message: string) => {
    setEditing(null);
    toast(message);
    await client.invalidateQueries();
  };

  const submit = async (values: Record<string, unknown>) => {
    try {
      if (editing === "new") {
        const body = { ...values };
        if (resource.termParam) body.term_id = term?.id;
        await api.post(`/${resource.id}`, body);
      } else {
        await api.patch(`/${resource.id}/${editing!.id}`, values);
      }
      await done(t("common.saved"));
    } catch (e) {
      toastError(e);
    }
  };

  const remove = async () => {
    if (editing === "new" || !editing || !window.confirm(t("common.confirmDelete"))) return;
    try {
      await api.delete(`/${resource.id}/${editing.id}`);
      await done(t("common.deleted"));
    } catch (e) {
      toastError(e);
    }
  };

  const expand = async () => {
    try {
      const result = await api.post<{ sessions: number }>(`/session-requirements/expand?term_id=${term?.id}`);
      toast(`${result.sessions} ${t("data.expanded")}`);
      await client.invalidateQueries();
    } catch (e) {
      toastError(e);
    }
  };

  if (query.isLoading) return <Skeleton rows={10} />;
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input className="input !w-64" placeholder={t("common.search")} value={filter} onChange={(e) => setFilter(e.target.value)} />
        <span className="text-muted">
          {table.getFilteredRowModel().rows.length} {t("common.rows")}
        </span>
        <div className="ms-auto flex gap-2">
          {resource.id === "session-requirements" && (
            <button className="btn" onClick={expand}>
              <RefreshCw size={14} /> {t("data.expand")}
            </button>
          )}
          <button className="btn btn-primary" onClick={() => setEditing("new")}>
            <Plus size={14} /> {t("common.add")}
          </button>
        </div>
      </div>

      {data.length === 0 ? (
        <Empty action />
      ) : (
        <div className="card overflow-x-auto">
          <table className="table">
            <thead>
              {table.getHeaderGroups().map((group) => (
                <tr key={group.id}>
                  {group.headers.map((header) => (
                    <th key={header.id}>
                      <button onClick={header.column.getToggleSortingHandler()}>
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        {{ asc: " ↑", desc: " ↓" }[header.column.getIsSorted() as string] ?? ""}
                      </button>
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => (
                <tr
                  key={row.id}
                  tabIndex={0}
                  className="cursor-pointer hover:bg-line/30"
                  onClick={() => setEditing(row.original)}
                  onKeyDown={(e) => e.key === "Enter" && setEditing(row.original)}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-end gap-2 p-2">
            <button className="btn" disabled={!table.getCanPreviousPage()} onClick={() => table.previousPage()}>
              ‹
            </button>
            <span className="text-muted">
              {table.getState().pagination.pageIndex + 1} / {Math.max(1, table.getPageCount())}
            </span>
            <button className="btn" disabled={!table.getCanNextPage()} onClick={() => table.nextPage()}>
              ›
            </button>
          </div>
        </div>
      )}

      {editing && (
        <Dialog side title={editing === "new" ? t("common.add") : t("common.edit")} onClose={() => setEditing(null)}>
          <ResourceForm
            fields={resource.fields}
            initial={editing === "new" ? (resource.defaults ?? {}) : editing}
            onSubmit={submit}
            onDelete={editing === "new" ? undefined : remove}
          />
        </Dialog>
      )}
    </>
  );
}
