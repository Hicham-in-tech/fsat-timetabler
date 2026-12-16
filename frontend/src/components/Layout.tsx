import clsx from "clsx";
import {
  BookOpen,
  CalendarDays,
  Cpu,
  Database,
  Download,
  GitBranch,
  HelpCircle,
  LayoutDashboard,
  LogOut,
  Moon,
  Search,
  Settings,
  SlidersHorizontal,
  Sun,
  Upload,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api, setSession } from "@/api/client";
import { useList, useTerm } from "@/api/hooks";
import { list, t } from "@/lib/i18n";
import { useApp } from "@/stores/app";
import { Dialog } from "./ui";

const NAV = [
  { to: "/", key: "dashboard", icon: LayoutDashboard },
  { to: "/data", key: "data", icon: Database },
  { to: "/import", key: "import", icon: Upload },
  { to: "/constraints", key: "constraints", icon: SlidersHorizontal },
  { to: "/generate", key: "generate", icon: Cpu },
  { to: "/versions", key: "versions", icon: GitBranch },
  { to: "/simulator", key: "simulator", icon: CalendarDays },
  { to: "/exports", key: "exports", icon: Download },
  { to: "/settings", key: "settings", icon: Settings },
];

export default function Layout() {
  const { dark, toggleTheme, setUser, setTerm, user } = useApp();
  const { term, terms } = useTerm();
  const navigate = useNavigate();
  const [palette, setPalette] = useState(false);
  const [help, setHelp] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest("input, textarea, select");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette(true);
      } else if (!typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        if (e.key === "g") navigate("/generate");
        if (e.key === "e") navigate("/exports");
        if (e.key === "/") {
          e.preventDefault();
          setPalette(true);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);

  const logout = async () => {
    await api.post("/auth/logout").catch(() => {});
    setSession(null);
    setUser(null);
  };

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-line bg-bg">
        <div className="flex flex-wrap items-center gap-2 px-4 pt-2 lg:px-8">
          <span className="me-4 flex items-center gap-2 text-base font-extrabold">
            <span className="grid h-8 w-8 place-items-center rounded-md bg-accent text-ink">F</span>
            {t("app")}
          </span>
          <button className="btn w-56 !justify-start !font-medium text-muted" onClick={() => setPalette(true)}>
            <Search size={14} /> {t("nav.search")} <kbd className="ms-auto font-mono text-xs">Ctrl K</kbd>
          </button>
          <div className="ms-auto flex flex-wrap items-center gap-2">
            {terms.length > 0 && (
              <select className="input !w-auto" aria-label={t("nav.term")} value={term?.id ?? ""} onChange={(e) => setTerm(e.target.value)}>
                {terms.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.label}
                  </option>
                ))}
              </select>
            )}
            <button className="btn" onClick={() => setHelp(true)} aria-label={t("nav.help")}>
              <HelpCircle size={16} />
            </button>
            <button className="btn" onClick={toggleTheme} aria-label={t("nav.theme")}>
              {dark ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            <button className="btn btn-ghost" onClick={logout} title={user?.email}>
              <LogOut size={14} /> {t("nav.logout")}
            </button>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-4 py-2 lg:px-8">
          {NAV.map(({ to, key, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                clsx(
                  "flex flex-none items-center gap-1.5 rounded-md px-3 py-1.5 font-medium",
                  isActive ? "bg-primary text-bg" : "hover:bg-soft",
                )
              }
            >
              <Icon size={15} aria-hidden /> {t(`nav.${key}`)}
            </NavLink>
          ))}
          <a
            className="ms-auto flex flex-none items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 font-bold text-ink"
            href="/guide.html"
            target="_blank"
            rel="noreferrer"
          >
            <BookOpen size={15} aria-hidden /> {t("nav.guide")}
          </a>
        </nav>
      </header>
      <main className="mx-auto min-w-0 max-w-[1700px] px-4 py-6 lg:px-8">
        <Outlet />
      </main>

      {palette && <Palette onClose={() => setPalette(false)} />}
      {help && (
        <Dialog title={t("help.title")} onClose={() => setHelp(false)}>
          <ol className="list-decimal space-y-2 ps-5">
            {list("help.steps").map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          <p className="mt-4 text-xs text-muted">{t("help.shortcuts")}</p>
        </Dialog>
      )}
    </div>
  );
}

/** Ctrl+K: jump to a page, or open the simulator on a promotion, teacher or room. */
function Palette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const { term } = useTerm();
  const [query, setQuery] = useState("");
  const promotions = useList("promotions", term ? `&term_id=${term.id}` : "");
  const teachers = useList("teachers");
  const rooms = useList("rooms");
  const entries = [
    ...NAV.map((n) => ({ label: t(`nav.${n.key}`), hint: "Page", to: n.to })),
    ...(promotions.data ?? []).map((p) => ({ label: p.code, hint: t("simulator.promotion"), to: `/simulator?view=promotion&id=${p.id}` })),
    ...(teachers.data ?? []).map((p) => ({
      label: p.display_name,
      hint: t("simulator.teacher"),
      to: `/simulator?view=teacher&id=${p.id}`,
    })),
    ...(rooms.data ?? []).map((p) => ({ label: p.name, hint: t("simulator.room"), to: `/simulator?view=room&id=${p.id}` })),
  ];
  const results = entries.filter((e) => e.label.toLowerCase().includes(query.toLowerCase())).slice(0, 12);
  const open = (to: string) => {
    navigate(to);
    onClose();
  };
  return (
    <Dialog title={t("nav.search")} onClose={onClose}>
      <input
        autoFocus
        className="input mb-2"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && results[0] && open(results[0].to)}
      />
      <ul>
        {results.map((e) => (
          <li key={e.to + e.label}>
            <button className="flex w-full justify-between rounded-md px-2 py-1.5 text-start hover:bg-line/50" onClick={() => open(e.to)}>
              <span>{e.label}</span>
              <span className="text-xs text-muted">{e.hint}</span>
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
