import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/context";
import { LoadingBlock } from "./StateViews";

export function ProtectedRoute({ adminOnly = false }: { adminOnly?: boolean }) {
  const { status, isAdmin } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <LoadingBlock label="Restoring session…" />;
  }

  if (status === "anonymous") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (adminOnly && !isAdmin) {
    return (
      <div className="state-block state-error" role="alert">
        You do not have permission to view this page.
      </div>
    );
  }

  return <Outlet />;
}
