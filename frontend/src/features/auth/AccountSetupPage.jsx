import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Button, Field, Input } from "../../components/ui";
import { AuthShell, Notice } from "./LoginPage";

// Opened from the WhatsApp welcome message a new Project Manager or
// Supervisor receives: ?view=account-setup&token=<one-time token>.
// The token is the only credential, so no sign-in is needed here.
export function AccountSetupPage({ token, onDone }) {
  const [account, setAccount] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api("/api/account-setup/lookup", { method: "POST", body: JSON.stringify({ token }), authFailure: "preserve" })
      .then(found => { if (active) setAccount(found); })
      .catch(caught => { if (active) setError(caught.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  async function submit(event) {
    event.preventDefault();
    const { password, confirm } = Object.fromEntries(new FormData(event.currentTarget));
    if (password !== confirm) { setError("The two passwords don't match."); return; }
    setError("");
    setBusy(true);
    try {
      const { email } = await api("/api/account-setup/complete", { method: "POST", body: JSON.stringify({ token, password }), authFailure: "preserve" });
      onDone(email);
    } catch (caught) {
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <main className="grid min-h-screen place-items-center bg-canvas text-sm text-slate-500">Checking your link…</main>;

  if (!account) {
    return <AuthShell eyebrow="Welcome to SiteOps" title="This link can't be used" subtitle="Set-password links work once, for 7 days.">
      <div className="mt-8 grid gap-5">
        <Notice error={error}/>
        <Button size="lg" variant="secondary" onClick={() => onDone("")}>Go to sign in</Button>
      </div>
    </AuthShell>;
  }

  return <AuthShell eyebrow={`Welcome, ${account.name}`} title="Set your password" subtitle={`You'll sign in to SiteOps with ${account.email} and this password. You can also use Google with the same email.`}>
    <form onSubmit={submit} className="mt-8 grid gap-3">
      <Field label="New password" htmlFor="setup-password"><Input id="setup-password" name="password" type="password" autoComplete="new-password" minLength={8} maxLength={72} required/></Field>
      <Field label="Confirm password" htmlFor="setup-confirm"><Input id="setup-confirm" name="confirm" type="password" autoComplete="new-password" minLength={8} maxLength={72} required/></Field>
      <p className="text-xs text-slate-500">At least 8 characters.</p>
      <Button type="submit" size="lg" loading={busy}>Set password</Button>
      <Notice error={error}/>
    </form>
  </AuthShell>;
}
