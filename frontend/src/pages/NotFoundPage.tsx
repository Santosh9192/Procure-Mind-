import { Link } from "react-router-dom";
import { Button, EmptyState } from "../components/ui";

export function NotFoundPage() {
  return (
    <div className="card">
      <EmptyState
        icon="search"
        title="Page not found"
        description="The page you asked for does not exist or was moved."
        action={
          <Link to="/">
            <Button icon="arrowLeft">Back to dashboard</Button>
          </Link>
        }
      />
    </div>
  );
}
