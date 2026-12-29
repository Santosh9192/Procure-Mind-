import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { AuthResponse, MeResponse, Organization, User } from "../lib/types";

interface AuthState {
  token: string | null;
  user: User | null;
  organization: Organization | null;
  setSession: (session: AuthResponse) => void;
  setMe: (me: MeResponse) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      organization: null,
      setSession: (session) =>
        set({
          token: session.access_token,
          user: session.user,
          organization: session.organization,
        }),
      setMe: (me) => set({ user: me.user, organization: me.organization }),
      logout: () => set({ token: null, user: null, organization: null }),
    }),
    { name: "procuremind-auth" },
  ),
);
