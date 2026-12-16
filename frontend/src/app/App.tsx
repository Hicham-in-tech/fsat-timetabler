import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { api, onExpired, refreshSession } from "@/api/client";
import Layout from "@/components/Layout";
import { Toasts } from "@/components/ui";
import Constraints from "@/pages/Constraints";
import Dashboard from "@/pages/Dashboard";
import DataPage from "@/pages/Data";
import Exports from "@/pages/Exports";
import Generate from "@/pages/Generate";
import Import from "@/pages/Import";
import Login from "@/pages/Login";
import Settings from "@/pages/Settings";
import Simulator from "@/pages/Simulator";
import Versions from "@/pages/Versions";
import { useApp } from "@/stores/app";

export default function App() {
  const { user, setUser, dark } = useApp();
  const [ready, setReady] = useState(false);
  const client = useQueryClient();

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    onExpired(() => setUser(null));
    refreshSession()
      .then(async (ok) => ok && setUser(await api.get("/auth/me")))
      .finally(() => setReady(true));
  }, [setUser]);

  useEffect(() => {
    if (!user) client.clear();
  }, [user, client]);

  if (!ready) return null;
  return (
    <>
      {user ? (
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/data" element={<DataPage />} />
            <Route path="/import" element={<Import />} />
            <Route path="/constraints" element={<Constraints />} />
            <Route path="/generate" element={<Generate />} />
            <Route path="/versions" element={<Versions />} />
            <Route path="/simulator/:versionId?" element={<Simulator />} />
            <Route path="/exports" element={<Exports />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      ) : (
        <Login />
      )}
      <Toasts />
    </>
  );
}
