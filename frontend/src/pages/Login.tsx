import { useState, type FormEvent } from "react";
import { api, setSession } from "@/api/client";
import { Field } from "@/components/ui";
import { t } from "@/lib/i18n";
import { useApp } from "@/stores/app";

export default function Login() {
  const setUser = useApp((s) => s.setUser);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await api.post<{ access_token: string; user: never }>("/auth/login", {
        email: form.get("email"),
        password: form.get("password"),
      });
      setSession(result.access_token);
      setUser(result.user);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen place-items-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 border-t-[3px] border-t-fg p-6">
        <div>
          <h1 className="text-3xl font-extrabold">{t("app")}</h1>
          <p className="text-muted">{t("login.subtitle")}</p>
        </div>
        <Field label={t("login.email")}>
          <input className="input" name="email" type="email" autoComplete="username" required autoFocus />
        </Field>
        <Field label={t("login.password")}>
          <input className="input" name="password" type="password" autoComplete="current-password" required />
        </Field>
        {error && (
          <p role="alert" className="text-bad">
            {error}
          </p>
        )}
        <button className="btn btn-primary w-full" disabled={busy}>
          {t("login.submit")}
        </button>
      </form>
    </div>
  );
}
