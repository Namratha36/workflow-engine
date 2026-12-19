import { TOKEN_KEY, USER_META_KEY } from "../api/client";

export interface JwtClaims {
  user_id: string;
  tenant_id: string;
  role: "admin" | "member";
  exp: number;
}

export interface UserMeta {
  tenantSlug: string;
  email: string;
}

export function decodeJwtClaims(token: string | null): JwtClaims | null {
  if (!token) return null;
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const payload = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload as JwtClaims;
  } catch {
    return null;
  }
}

export function getAuthState(): {
  token: string | null;
  claims: JwtClaims | null;
  meta: UserMeta | null;
} {
  const token = localStorage.getItem(TOKEN_KEY);
  const claims = decodeJwtClaims(token);
  let meta: UserMeta | null = null;
  try {
    const raw = localStorage.getItem(USER_META_KEY);
    if (raw) meta = JSON.parse(raw) as UserMeta;
  } catch {
    meta = null;
  }
  return { token, claims, meta };
}

export function saveAuth(token: string, meta: UserMeta): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_META_KEY, JSON.stringify(meta));
}

export function clearAuth(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_META_KEY);
}
