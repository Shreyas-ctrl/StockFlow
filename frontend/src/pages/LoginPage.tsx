import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/context";
import { Field } from "../components/Field";
import { ErrorBanner } from "../components/StateViews";

export function LoginPage() {
  const { login, status } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("admin@stockflow.dev");
  const [password, setPassword] = useState("Admin@12345");
  const [error, setError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);

  const from = (location.state as { from?: string } | null)?.from ?? "/";

  if (status === "authenticated") {
    return <Navigate to={from} replace />;
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={handleSubmit}>
        <div className="brand brand-large">
          <span className="brand-mark">SF</span>
          <span className="brand-name">StockFlow</span>
        </div>
        <h1>Sign in</h1>
        <p className="page-subtitle">
          Multi-warehouse inventory &amp; order management.
        </p>

        <ErrorBanner error={error} />

        <Field label="Email" htmlFor="login-email">
          <input
            id="login-email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </Field>

        <Field label="Password" htmlFor="login-password">
          <input
            id="login-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </Field>

        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Signing in…" : "Sign in"}
        </button>

        <div className="login-hint">
          <strong>Development accounts</strong>
          <ul>
            <li>admin@stockflow.dev / Admin@12345</li>
            <li>manager@stockflow.dev / Manager@12345</li>
            <li>operator@stockflow.dev / Operator@12345</li>
          </ul>
        </div>
      </form>
    </div>
  );
}
