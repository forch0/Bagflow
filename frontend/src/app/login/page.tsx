"use client";

import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      const next = params.get("next");
      router.push(next && next.startsWith("/") ? next : "/queue");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.status === 429 && err.retryAfter
            ? `Rate limited — retry in ${err.retryAfter}s`
            : (err.detail ?? err.title)
          : "Unable to reach the API",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center">
      <form
        onSubmit={submit}
        className="w-80 space-y-4 rounded border border-[var(--border)] bg-[var(--panel)] p-6"
      >
        <div>
          <h1 className="text-lg font-semibold">BagFlow Ops</h1>
          <p className="text-xs text-[var(--muted)]">
            Detect the risk. Coordinate the recovery. Verify the outcome.
          </p>
        </div>
        <label className="block space-y-1">
          <span className="text-xs text-[var(--muted)]">Email</span>
          <input
            type="email"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1.5 text-sm outline-none focus:border-[var(--medium)]"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-xs text-[var(--muted)]">Password</span>
          <input
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded border border-[var(--border)] bg-transparent px-2 py-1.5 text-sm outline-none focus:border-[var(--medium)]"
          />
        </label>
        {error && <p className="text-xs text-[var(--critical)]">{error}</p>}
        <button
          disabled={busy}
          className="w-full rounded bg-[var(--medium)]/20 py-1.5 text-sm font-medium text-[var(--medium)] hover:bg-[var(--medium)]/30 disabled:opacity-50"
        >
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
