import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { Navigate, useLocation, useNavigate } from "react-router";
import { BrandMark } from "../components/BrandMark";
import { ApiError } from "../lib/api";
import { isAuthenticated, login } from "../lib/auth";
import "./LoginPage.css";

interface LocationState {
  from?: string;
}

function describeError(error: unknown): string {
  if (error instanceof ApiError && error.status === 401) {
    return "Email atau password salah";
  }
  return error instanceof Error ? error.message : "Login gagal, coba lagi";
}

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as LocationState | null)?.from ?? "/";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const mutation = useMutation({
    mutationFn: () => login({ email: email.trim(), password }),
    onSuccess: () => navigate(from, { replace: true }),
  });

  if (isAuthenticated()) {
    return <Navigate to={from} replace />;
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    mutation.mutate();
  }

  const pending = mutation.isPending;

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-title">
        <div className="login-card__brand">
          <span className="login-card__logo">
            <BrandMark size={20} />
          </span>
          <span>DevPulse</span>
        </div>

        <div className="login-card__heading">
          <h1 id="login-title" className="login-card__title">
            Masuk ke dashboard
          </h1>
          <p className="login-card__subtitle">
            Kelola monitor dan pantau status layananmu dalam satu tempat.
          </p>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          <label className="login-field">
            <span>Email</span>
            <input
              type="email"
              autoComplete="username"
              placeholder="nama@email.com"
              required
              value={email}
              disabled={pending}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>

          <label className="login-field">
            <span>Password</span>
            <input
              type="password"
              autoComplete="current-password"
              placeholder="Masukkan password"
              required
              value={password}
              disabled={pending}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>

          {mutation.isError && (
            <p role="alert" className="login-error">
              {describeError(mutation.error)}
            </p>
          )}

          <button type="submit" className="btn btn--primary btn--block login-submit" disabled={pending}>
            {pending ? "Memasuki..." : "Masuk"}
          </button>
        </form>

        <p className="login-card__footer">Akses pribadi · DevPulse</p>
      </section>
    </main>
  );
}
