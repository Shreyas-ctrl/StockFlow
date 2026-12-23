import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="state-block state-error">
      <div>
        <strong>Page not found</strong>
        <p>The page you are looking for does not exist.</p>
      </div>
      <Link className="btn btn-secondary" to="/">
        Back to dashboard
      </Link>
    </div>
  );
}
