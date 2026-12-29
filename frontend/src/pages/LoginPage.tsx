import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Navigate, useNavigate } from "react-router-dom";
import { authApi } from "../lib/endpoints";
import { getErrorMessage } from "../lib/utils";
import { useAuthStore } from "../store/auth";
import { Icon } from "../components/icons";
import { Button, Field, Input } from "../components/ui";

const loginSchema = z.object({
  email: z.string().min(1, "Enter your email.").email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

const registerSchema = z.object({
  organization_name: z
    .string()
    .min(2, "Organization name must have at least 2 characters.")
    .max(255, "Organization name is too long."),
  full_name: z
    .string()
    .min(2, "Full name must have at least 2 characters.")
    .max(255, "Full name is too long."),
  email: z.string().min(1, "Enter your email.").email("Enter a valid email address."),
  password: z
    .string()
    .min(10, "Password must have at least 10 characters.")
    .max(128, "Password is too long.")
    .regex(/[A-Za-z]/, "Password must contain a letter.")
    .regex(/\d/, "Password must contain a number."),
});

type LoginValues = z.infer<typeof loginSchema>;
type RegisterValues = z.infer<typeof registerSchema>;

const features = [
  {
    icon: "search" as const,
    title: "Controlled investigations",
    text: "A supervised agent workflow collects evidence, then stops for human review.",
  },
  {
    icon: "book" as const,
    title: "Grounded answers",
    text: "Policy questions return citations with real document pages.",
  },
  {
    icon: "shield" as const,
    title: "Read-only agents",
    text: "Agents cannot pay, approve, delete or change a bank account.",
  },
  {
    icon: "history" as const,
    title: "Auditable by design",
    text: "Every step, tool call and decision is recorded for review.",
  },
];

export function LoginPage() {
  const token = useAuthStore((state) => state.token);
  const setSession = useAuthStore((state) => state.setSession);
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);

  const loginForm = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });
  const registerForm = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { organization_name: "", full_name: "", email: "", password: "" },
  });

  if (token) return <Navigate to="/" replace />;

  const onLogin = async (values: LoginValues) => {
    setError(null);
    try {
      const session = await authApi.login(values.email, values.password);
      setSession(session);
      navigate("/", { replace: true });
    } catch (caught) {
      setError(getErrorMessage(caught));
    }
  };

  const onRegister = async (values: RegisterValues) => {
    setError(null);
    try {
      const session = await authApi.register(values);
      setSession(session);
      navigate("/", { replace: true });
    } catch (caught) {
      setError(getErrorMessage(caught));
    }
  };

  const loading = loginForm.formState.isSubmitting || registerForm.formState.isSubmitting;

  return (
    <div className="flex min-h-screen bg-white">
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-navy-900 p-10 text-white lg:flex xl:p-14">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,.6) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.6) 1px, transparent 1px)",
            backgroundSize: "44px 44px",
          }}
        />
        <div className="pointer-events-none absolute -right-24 top-24 h-80 w-80 rounded-full bg-brand-500/20 blur-3xl" />
        <div className="relative flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-700">
            <Icon name="shield" size={21} />
          </div>
          <div>
            <p className="text-base font-bold tracking-tight">ProcureMind</p>
            <p className="text-[10px] uppercase tracking-[0.16em] text-slate-400">
              Procurement intelligence
            </p>
          </div>
        </div>

        <div className="relative max-w-lg">
          <p className="mb-4 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-[11px] font-semibold text-brand-200">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            Financial intelligence platform
          </p>
          <h1 className="text-3xl font-bold leading-tight tracking-tight xl:text-4xl">
            See the risk before the payment leaves.
          </h1>
          <p className="mt-4 text-sm leading-6 text-slate-300">
            Connect invoices, vendors, purchase orders and procurement policy in one
            investigation workspace. Every finding points back to a real record.
          </p>

          <div className="mt-9 grid gap-4 sm:grid-cols-2">
            {features.map((feature) => (
              <div key={feature.title} className="rounded-xl border border-white/10 bg-white/[0.04] p-4">
                <Icon name={feature.icon} size={18} className="text-brand-300" />
                <p className="mt-3 text-xs font-semibold text-white">{feature.title}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{feature.text}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="relative flex items-center gap-2 text-[11px] text-slate-500">
          <Icon name="lock" size={13} className="text-emerald-400" />
          Local models and documents. Your data stays inside your environment.
        </div>
      </div>

      <div className="flex flex-1 items-center justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900 text-white">
              <Icon name="shield" size={20} />
            </div>
            <div>
              <p className="text-base font-bold text-navy-900">ProcureMind</p>
              <p className="text-[10px] uppercase tracking-[0.14em] text-slate-500">
                Procurement intelligence
              </p>
            </div>
          </div>

          <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-brand-600">
            {mode === "login" ? "Welcome back" : "Create workspace"}
          </p>
          <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-navy-900">
            {mode === "login" ? "Sign in to your workspace" : "Start your ProcureMind workspace"}
          </h2>
          <p className="mt-1.5 text-sm text-slate-500">
            {mode === "login"
              ? "Use your organization account to continue."
              : "Create an organization and its first administrator account."}
          </p>

          <div className="mt-6 flex rounded-lg bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`flex-1 rounded-md px-3 py-2 text-xs font-semibold transition ${
                mode === "login" ? "bg-white text-navy-900 shadow-sm" : "text-slate-500"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`flex-1 rounded-md px-3 py-2 text-xs font-semibold transition ${
                mode === "register" ? "bg-white text-navy-900 shadow-sm" : "text-slate-500"
              }`}
            >
              New organization
            </button>
          </div>

          {error ? (
            <div
              role="alert"
              className="mt-5 flex items-start gap-2.5 rounded-lg border border-rose-100 bg-rose-50 px-3.5 py-3 text-xs text-rose-700"
            >
              <Icon name="warning" size={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          {mode === "login" ? (
            <form className="mt-5 space-y-4" onSubmit={loginForm.handleSubmit(onLogin)} noValidate>
              <Field label="Work email" htmlFor="email" error={loginForm.formState.errors.email?.message}>
                <Input
                  id="email"
                  type="email"
                  autoComplete="email"
                  placeholder="you@company.com"
                  {...loginForm.register("email")}
                />
              </Field>
              <Field
                label="Password"
                htmlFor="password"
                error={loginForm.formState.errors.password?.message}
              >
                <div className="relative">
                  <Input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    className="pr-10"
                    {...loginForm.register("password")}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((show) => !show)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-slate-400 hover:text-slate-700"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    <Icon name="eye" size={16} />
                  </button>
                </div>
              </Field>
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Sign in
              </Button>
            </form>
          ) : (
            <form className="mt-5 space-y-4" onSubmit={registerForm.handleSubmit(onRegister)} noValidate>
              <Field
                label="Organization name"
                htmlFor="organization_name"
                error={registerForm.formState.errors.organization_name?.message}
              >
                <Input
                  id="organization_name"
                  placeholder="Northwind Procurement"
                  autoComplete="organization"
                  {...registerForm.register("organization_name")}
                />
              </Field>
              <Field
                label="Full name"
                htmlFor="full_name"
                error={registerForm.formState.errors.full_name?.message}
              >
                <Input
                  id="full_name"
                  placeholder="Alex Morgan"
                  autoComplete="name"
                  {...registerForm.register("full_name")}
                />
              </Field>
              <Field label="Work email" htmlFor="register_email" error={registerForm.formState.errors.email?.message}>
                <Input
                  id="register_email"
                  type="email"
                  placeholder="you@company.com"
                  autoComplete="email"
                  {...registerForm.register("email")}
                />
              </Field>
              <Field
                label="Password"
                htmlFor="register_password"
                error={registerForm.formState.errors.password?.message}
                hint="At least 10 characters, with a letter and a number."
              >
                <Input
                  id="register_password"
                  type="password"
                  placeholder="Create a strong password"
                  autoComplete="new-password"
                  {...registerForm.register("password")}
                />
              </Field>
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Create workspace
              </Button>
            </form>
          )}

          <p className="mt-8 text-center text-[11px] text-slate-400">
            ProcureMind gives decision support, not final fraud verdicts. A human reviews every
            consequential action.
          </p>
        </div>
      </div>
    </div>
  );
}
