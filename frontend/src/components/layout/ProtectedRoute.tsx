import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuthStore } from "../../store/auth";
import type { UserRole } from "../../lib/types";
import { EmptyState } from "../ui";
import { Link } from "react-router-dom";
import { Button } from "../ui";

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const token = useAuthStore((state) => state.token);
  const location = useLocation();
  if (!token) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

export function RoleRoute({ roles, children }: { roles: UserRole[]; children: ReactNode }) {
  const user = useAuthStore((state) => state.user);
  if (!user || !roles.includes(user.role)) {
    return (
      <div className="card">
        <EmptyState
          icon="lock"
          title="You do not have access to this page"
          description="Ask an administrator if you need this permission. Your role still has access to the rest of the workspace."
          action={
            <Link to="/">
              <Button variant="secondary" icon="arrowLeft">
                Back to dashboard
              </Button>
            </Link>
          }
        />
      </div>
    );
  }
  return <>{children}</>;
}
