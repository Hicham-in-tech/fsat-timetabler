import { create } from "zustand";

interface User {
  email: string;
  full_name: string;
  roles: string[];
}

interface Toast {
  id: number;
  message: string;
  tone: "ok" | "warn" | "bad";
}

interface AppState {
  user: User | null;
  termId: string | null;
  dark: boolean;
  toasts: Toast[];
  setUser: (user: User | null) => void;
  setTerm: (termId: string) => void;
  toggleTheme: () => void;
  toast: (message: string, tone?: Toast["tone"]) => void;
  dismiss: (id: number) => void;
}

function storage(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

let nextToast = 1;

export const useApp = create<AppState>((set, get) => ({
  user: null,
  termId: storage("fsat.term"),
  dark: storage("fsat.theme") === "dark",
  toasts: [],
  setUser: (user) => set({ user }),
  setTerm: (termId) => {
    localStorage.setItem("fsat.term", termId);
    set({ termId });
  },
  toggleTheme: () => {
    const dark = !get().dark;
    localStorage.setItem("fsat.theme", dark ? "dark" : "light");
    set({ dark });
  },
  toast: (message, tone = "ok") => {
    const id = nextToast++;
    set({ toasts: [...get().toasts, { id, message, tone }] });
    setTimeout(() => get().dismiss(id), tone === "bad" ? 9000 : 5000);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((x) => x.id !== id) }),
}));

export const toastError = (error: unknown) => useApp.getState().toast(error instanceof Error ? error.message : String(error), "bad");
