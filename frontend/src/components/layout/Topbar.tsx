import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { dashboardApi } from "../../lib/endpoints";
import { initials } from "../../lib/utils";
import { roleLabel } from "../../lib/permissions";
import { useAuthStore } from "../../store/auth";
import { useUIStore } from "../../store/ui";
import { Icon } from "../icons";
import { Button, IconButton } from "../ui";

const titles: Record<string, string> = {
  "/": "Dashboard",
  "/invoices": "Invoices",
  "/vendors": "Vendors",
  "/purchase-orders": "Purchase orders",
  "/risk-alerts": "Risk alerts",
  "/investigations": "Investigation workspace",
  "/approvals": "Approvals",
  "/knowledge": "Knowledge base",
  "/assistant": "AI assistant",
  "/reports": "Reports",
  "/audit-logs": "Audit logs",
  "/users": "User management",
  "/settings": "Settings",
};

export function Topbar() {
  const location = useLocation();
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const organization = useAuthStore((state) => state.organization);
  const logout = useAuthStore((state) => state.logout);
  const setSidebarOpen = useUIStore((state) => state.setSidebarOpen);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const { data: dashboard } = useQuery({
    queryKey: ["dashboard", "summary"],
    queryFn: dashboardApi.summary,
    staleTime: 60_000,
  });

  const segment = `/${location.pathname.split("/")[1] ?? ""}`;
  const title = titles[segment] ?? "ProcureMind";

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
      <div className="flex min-w-0 items-center gap-2.5">
        <IconButton
          icon="menu"
          label="Open navigation"
          className="lg:hidden"
          onClick={() => setSidebarOpen(true)}
        />
        <div className="min-w-0">
          <p className="hidden text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-400 sm:block">
            {organization?.name ?? "Workspace"}
          </p>
          <h2 className="truncate text-sm font-semibold text-navy-900">{title}</h2>
        </div>
      </div>

      <div className="flex items-center gap-1.5 sm:gap-3">
        <span className="hidden items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[10px] font-semibold text-emerald-700 md:inline-flex">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          Local-first
        </span>

        <Link
          to="/risk-alerts?status=open"
          className="relative inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900"
          aria-label="Open risk alerts"
          title="Open risk alerts"
        >
          <Icon name="alert" size={18} />
          {(dashboard?.open_alert_count ?? 0) > 0 ? (
            <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[9px] font-bold text-white">
              {dashboard?.open_alert_count && dashboard.open_alert_count > 99
                ? "99+"
                : dashboard?.open_alert_count}
            </span>
          ) : null}
        </Link>

        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            className="flex items-center gap-2 rounded-lg p-1 pr-1.5 transition-colors hover:bg-slate-100"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-navy-900 text-[11px] font-bold text-white">
              {initials(user?.full_name ?? "User")}
            </span>
            <span className="hidden text-left sm:block">
              <span className="block max-w-[130px] truncate text-xs font-semibold text-slate-800">
                {user?.full_name}
              </span>
              <span className="block text-[10px] text-slate-500">{roleLabel(user?.role)}</span>
            </span>
            <Icon name="chevronDown" size={14} className="hidden text-slate-400 sm:block" />
          </button>

          {menuOpen ? (
            <div
              role="menu"
              className="absolute right-0 top-12 w-64 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lift animate-fade-in"
            >
              <div className="border-b border-slate-100 px-4 py-3">
                <p className="truncate text-sm font-semibold text-navy-900">{user?.full_name}</p>
                <p className="truncate text-xs text-slate-500">{user?.email}</p>
                <span className="mt-2 inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                  {roleLabel(user?.role)}
                </span>
              </div>
              <div className="p-1.5">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => navigate("/settings")}
                  className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                >
                  <Icon name="settings" size={16} /> Workspace settings
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    logout();
                    navigate("/login");
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-rose-600 hover:bg-rose-50"
                >
                  <Icon name="logout" size={16} /> Sign out
                </button>
              </div>
            </div>
          ) : null}
        </div>

        <Button
          variant="secondary"
          size="sm"
          icon="sparkles"
          className="hidden xl:inline-flex"
          onClick={() => navigate("/assistant")}
        >
          Ask AI
        </Button>
      </div>
    </header>
  );
}
