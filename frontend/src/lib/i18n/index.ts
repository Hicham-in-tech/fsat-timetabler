import fr from "./fr.json";

// Adding Arabic later: import ar.json, register it here with dir "rtl" (layout uses logical properties).
const locales = { fr: { messages: fr, dir: "ltr" } } as const;
const current = locales.fr;

export const direction = current.dir;

export function t(key: string): string {
  const value = key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], current.messages);
  return typeof value === "string" ? value : key;
}

export function list(key: string): string[] {
  const value = key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], current.messages);
  return Array.isArray(value) ? (value as string[]) : [];
}
