import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { orgApi } from "../lib/endpoints";
import { formatDateTime, getErrorMessage, initials } from "../lib/utils";
import { isAdmin, roleLabel } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  Card,
  CardHeader,
  ErrorState,
  Field,
  Input,
  KeyValue,
  PageHeader,
  Skeleton,
  StatusBadge,
} from "../components/ui";

const orgSchema = z.object({
  name: z.string().min(2, "Organization name must have at least 2 characters.").max(255),
});

type OrgValues = z.infer<typeof orgSchema>;

export function SettingsPage() {
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);
  const organization = useAuthStore((state) => state.organization);
  const admin = isAdmin(user?.role);

  const orgQuery = useQuery({ queryKey: ["organization", "current"], queryFn: orgApi.get });
  const form = useForm<OrgValues>({
    resolver: zodResolver(orgSchema),
    defaultValues: { name: organization?.name ?? "" },
  });

  useEffect(() => {
    if (orgQuery.data) form.reset({ name: orgQuery.data.name });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgQuery.data]);

  const update = useMutation({
    mutationFn: (values: OrgValues) => orgApi.update(values.name),
    onSuccess: (updated) => {
      useAuthStore.setState({ organization: updated });
      queryClient.invalidateQueries({ queryKey: ["organization", "current"] });
      queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      toast("Organization updated", "success", "The new name is saved.");
    },
    onError: (error) => toast("Could not update organization", "error", getErrorMessage(error)),
  });

  return (
    <>
      <PageHeader
        eyebrow="Governance"
        title="Settings"
        description="Workspace profile, account details and local intelligence controls."
      />

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Organization profile"
              description="This name appears in the navigation and reports."
            />
            {orgQuery.isLoading ? (
              <div className="space-y-3 p-5">
                <Skeleton className="h-9 w-64" />
                <Skeleton className="h-9 w-32" />
              </div>
            ) : orgQuery.isError ? (
              <ErrorState message={getErrorMessage(orgQuery.error)} onRetry={() => orgQuery.refetch()} compact />
            ) : (
              <form className="p-5" onSubmit={form.handleSubmit((values) => update.mutate(values))}>
                <div className="max-w-md space-y-4">
                  <Field label="Organization name" error={form.formState.errors.name?.message} required>
                    <Input {...form.register("name")} disabled={!admin} />
                  </Field>
                  <dl className="grid grid-cols-2 gap-4 rounded-lg bg-slate-50 p-4">
                    <KeyValue label="Workspace slug">{orgQuery.data?.slug || "—"}</KeyValue>
                    <KeyValue label="Created">{formatDateTime(orgQuery.data?.created_at)}</KeyValue>
                    <KeyValue label="Status">
                      <StatusBadge value={orgQuery.data?.is_active ? "active" : "inactive"} />
                    </KeyValue>
                    <KeyValue label="Your role">{roleLabel(user?.role)}</KeyValue>
                  </dl>
                  {admin ? (
                    <Button type="submit" loading={update.isPending}>
                      Save organization
                    </Button>
                  ) : (
                    <p className="text-[11px] text-slate-400">Only an administrator can rename the organization.</p>
                  )}
                </div>
              </form>
            )}
          </Card>

          <Card>
            <CardHeader title="Local intelligence" description="How ProcureMind handles documents and AI." />
            <div className="grid gap-3 p-5 sm:grid-cols-2">
              {[
                {
                  icon: "lock" as const,
                  title: "Data residency",
                  text: "Documents, vectors and investigation evidence stay in your environment.",
                },
                {
                  icon: "sparkles" as const,
                  title: "Local model",
                  text: "The assistant uses a local Ollama model. Answers require retrieved document evidence.",
                },
                {
                  icon: "shield" as const,
                  title: "Read-only agents",
                  text: "Agents cannot execute payments, change bank accounts, delete records or approve transactions.",
                },
                {
                  icon: "approval" as const,
                  title: "Human gate",
                  text: "Every recommendation stops for human review before a consequential action.",
                },
              ].map((item) => (
                <div key={item.title} className="rounded-lg border border-slate-200 p-3.5">
                  <Icon name={item.icon} size={16} className="text-brand-600" />
                  <p className="mt-2 text-xs font-semibold text-navy-900">{item.title}</p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-slate-500">{item.text}</p>
                </div>
              ))}
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="My account" />
            <div className="p-5">
              <div className="flex items-center gap-3">
                <span className="flex h-11 w-11 items-center justify-center rounded-full bg-navy-900 text-sm font-bold text-white">
                  {initials(user?.full_name ?? "User")}
                </span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-navy-900">{user?.full_name}</p>
                  <p className="truncate text-[11px] text-slate-500">{user?.email}</p>
                </div>
              </div>
              <dl className="mt-4 space-y-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-500">Role</dt>
                  <dd className="font-semibold text-slate-800">{roleLabel(user?.role)}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-500">Status</dt>
                  <dd><StatusBadge value={user?.is_active ? "active" : "inactive"} /></dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-500">Last login</dt>
                  <dd className="text-right text-[11px] font-medium text-slate-700">{formatDateTime(user?.last_login_at)}</dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-500">Member since</dt>
                  <dd className="text-right text-[11px] font-medium text-slate-700">{formatDateTime(user?.created_at)}</dd>
                </div>
              </dl>
              <p className="mt-4 text-[10px] leading-relaxed text-slate-400">
                Ask an administrator to change your name, role or account status.
              </p>
            </div>
          </Card>

          <Card>
            <CardHeader title="Detection controls" description="Rules and thresholds." />
            <div className="p-5">
              <p className="text-[11px] leading-relaxed text-slate-500">
                Risk rules are deterministic. Review the enabled rules and their severities with the
                alert register.
              </p>
              <Link
                to="/risk-alerts"
                className="mt-3 flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2.5 text-xs font-semibold text-slate-700 hover:border-brand-200 hover:bg-brand-50/40 hover:text-brand-700"
              >
                Review detection rules <Icon name="arrowRight" size={13} />
              </Link>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
