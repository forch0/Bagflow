"use client";

import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, post, tokens } from "./api";

export interface Role {
  role: string;
  scope_station_id: string | null;
  scope_area: string | null;
}

export interface Me {
  id: string;
  email: string;
  display_name: string;
  organisation_id: string;
  roles: Role[];
  team_ids: string[];
  capabilities: string[];
}

interface AuthState {
  me: Me | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  can: (capability: string) => boolean;
}

const AuthContext = createContext<AuthState>({
  me: null,
  loading: true,
  login: async () => {},
  logout: () => {},
  can: () => false,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const qc = useQueryClient();
  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/auth/me"),
    enabled: !!tokens.access,
    retry: false,
    staleTime: Infinity,
  });
  const me = meQuery.data ?? null;
  const loading = !!tokens.access && meQuery.isPending;

  useEffect(() => {
    if (meQuery.isError) tokens.clear();
  }, [meQuery.isError]);

  const login = async (email: string, password: string) => {
    const res = await post<{
      access_token: string;
      refresh_token?: string;
      token_type: string;
    }>("/auth/login", { email, password });
    tokens.set(res.access_token, res.refresh_token ?? null);
    qc.setQueryData(["me"], await api<Me>("/auth/me"));
  };

  const logout = () => {
    tokens.clear();
    qc.clear();
    router.push("/login");
  };

  const can = (cap: string) => me?.capabilities.includes(cap) ?? false;

  return (
    <AuthContext.Provider value={{ me, loading, login, logout, can }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

export function Can({ capability, children }: { capability: string; children: ReactNode }) {
  const { can } = useAuth();
  return can(capability) ? <>{children}</> : null;
}
