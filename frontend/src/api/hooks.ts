import { useQuery } from "@tanstack/react-query";
import { useApp } from "@/stores/app";
import { api } from "./client";
import type { Page, Row, Version } from "./types";

export function useList(resource: string, params = "") {
  return useQuery({
    queryKey: [resource, params],
    queryFn: () => api.get<Page<Row>>(`/${resource}?size=5000${params}`).then((p) => p.items),
  });
}

/** The selected term, defaulting to the first one. */
export function useTerm() {
  const termId = useApp((s) => s.termId);
  const terms = useList("terms");
  const term = terms.data?.find((x) => x.id === termId) ?? terms.data?.[0];
  return { term, terms: terms.data ?? [], loading: terms.isLoading };
}

export function useVersions(termId: string | undefined) {
  return useQuery({
    queryKey: ["versions", termId],
    queryFn: () => api.get<Version[]>(`/versions?term_id=${termId}`),
    enabled: !!termId,
  });
}
