import type { ReactNode } from "react";
import { describeError } from "../lib/errors";

export function LoadingBlock({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="state-block" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyBlock({ label = "Nothing to show yet." }: { label?: string }) {
  return <div className="state-block state-empty">{label}</div>;
}

export function ErrorBlock({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const message = describeError(error);
  return (
    <div className="state-block state-error" role="alert">
      <div>
        <strong>Something went wrong.</strong>
        <p>{message}</p>
      </div>
      {onRetry ? (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

export function ErrorBanner({
  error,
  onDismiss,
}: {
  error: unknown;
  onDismiss?: () => void;
}) {
  if (!error) {
    return null;
  }
  return (
    <div className="banner banner-error" role="alert">
      <span>{describeError(error)}</span>
      {onDismiss ? (
        <button
          type="button"
          className="banner-close"
          aria-label="Dismiss"
          onClick={onDismiss}
        >
          ×
        </button>
      ) : null}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONES[status] ?? "neutral";
  return <span className={`badge badge-${tone}`}>{status}</span>;
}

const STATUS_TONES: Record<string, string> = {
  DRAFT: "neutral",
  PLACED: "info",
  RESERVED: "warning",
  FULFILLED: "success",
  CANCELLED: "danger",
  RECEIPT: "success",
  ADJUSTMENT: "info",
  RESERVATION: "warning",
  RELEASE: "neutral",
  FULFILL: "success",
};

export function PageShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="page">
      <header className="page-header">
        <div>
          <h1>{title}</h1>
          {subtitle ? <p className="page-subtitle">{subtitle}</p> : null}
        </div>
        {actions ? <div className="page-actions">{actions}</div> : null}
      </header>
      {children}
    </section>
  );
}
