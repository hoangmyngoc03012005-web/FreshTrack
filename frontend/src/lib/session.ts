import { useQuery } from "@tanstack/react-query";

import { api, ApiError } from "./api";
import type { Session } from "./types";

export const SESSION_KEY = ["session"];

async function fetchSession(): Promise<Session | null> {
  try {
    return await api<Session>("/auth/me");
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function useSession() {
  return useQuery({ queryKey: SESSION_KEY, queryFn: fetchSession, retry: false, staleTime: 60_000 });
}

/** CB1: only the Coordinator enters store demand. The backend enforces the same rule. */
export const DEMAND_EDITOR_ROLE = "Điều phối viên";

export function levelOf(session: Session, code: string): string | undefined {
  return session.permissions.find((permission) => permission.code === code)?.level;
}
