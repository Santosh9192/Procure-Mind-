import { NavLink } from "react-router-dom";
import { cn } from "../../lib/utils";
import { useAuthStore } from "../../store/auth";
import type { UserRole } from "../../lib/types";
import { Icon, type IconName } from "../icons";
import { useUIStore } from "../../store/ui";

interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
  roles?: UserRole[];
}

interface NavSection {
  label: string;
  items: NavItem[];
}

const sections: NavSection[] = [
  {
    label: "Overview",
    items: [{ to: "/", label: "Dashboard", icon: "dashboard", end: true }],
  },
  {
    label: "Procure to pay",
    items: [
      { to: "/invoices", label: "Invoices", icon: "invoice" },
      { to: "/vendors", label: "Vendors", icon: "building" },
      { to: "/purchase-orders", label: "Purchase orders", icon: "cart" },
    ],
  },
  {
    label: "Risk & investigations",
    items: [
      { to: "/risk-alerts", label: "Risk alerts", icon: "alert" },
      { to: "/investigations", label: "Investigations", icon: "search" },
      {
        to: "/approvals",
        label: "Approvals",
        icon: "approval",
        roles: ["admin", "procurement_manager"],
      },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { to: "/knowledge", label: "Knowledge base", icon: "book" },
      { to: "/assistant", label: "AI assistant", icon: "sparkles" },
      { to: "/reports", label: "Reports", icon: "report" },
    ],
  },
  {
    label: "Governance",
    items: [
      {
        to: "/audit-logs",
        label: "Audit logs",
        icon: "history",
        roles: ["admin", "auditor"],
      },
      { to: "/users", label: "User management", icon: "users", roles: ["admin"] },
      { to: "/settings", label: "Settings", icon: "settings" },
    ],
  },
];

export function Sidebar() {
  const user = useAuthStore((state) => state.user);
  const organization = useAuthStore((state) => state.organization);
  const setSidebarOpen = useUIStore((state) => state.setSidebarOpen);

  return (
    <div className="flex h-full flex-col bg-navy-900 text-slate-200">
      <div className="flex h-16 items-center gap-3 px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-brand-400 to-brand-700 text-white shadow-inner">
          <Icon name="shield" size={19} />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-bold tracking-tight text-white">ProcureMind</p>
          <p className="truncate text-[10px] uppercase tracking-[0.12em] text-slate-400">
            Procurement intelligence
          </p>
        </div>
      </div>

      <nav className="scrollbar-thin flex-1 overflow-y-auto px-3 pb-4">
        {sections.map((section) => {
          const visibleItems = section.items.filter((item) => {
            if (item.roles && (!user?.role || !item.roles.includes(user.role))) return false;
            return true;
          });
          if (visibleItems.length === 0) return null;
          return (
            <div key={section.label} className="mb-5">
              <p className="mb-1.5 px-2 text-[10px] font-bold uppercase tracking-[0.14em] text-slate-500">
                {section.label}
              </p>
              <div className="space-y-0.5">
                {visibleItems.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={() => setSidebarOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors",
                        isActive
                          ? "bg-white/10 text-white shadow-sm"
                          : "text-slate-400 hover:bg-white/5 hover:text-slate-100",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <Icon
                          name={item.icon}
                          size={17}
                          className={isActive ? "text-brand-300" : "text-slate-500 group-hover:text-slate-300"}
                        />
                        <span>{item.label}</span>
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="border-t border-white/10 p-3">
        <div className="rounded-lg bg-white/5 p-3">
          <div className="flex items-center gap-2 text-[11px] font-semibold text-slate-200">
            <Icon name="lock" size={13} className="text-emerald-400" />
            Local-first intelligence
          </div>
          <p className="mt-1 text-[10px] leading-relaxed text-slate-400">
            Models and documents stay inside your environment.
          </p>
        </div>
        <p className="mt-3 truncate px-1 text-[10px] text-slate-500">
          {organization?.name ?? "Organization"} · v1.0
        </p>
      </div>
    </div>
  );
}
