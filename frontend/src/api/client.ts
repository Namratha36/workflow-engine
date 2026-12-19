import axios from "axios";

export const TOKEN_KEY = "wf_jwt_token";
export const USER_META_KEY = "wf_user_meta";

export const api = axios.create({
  baseURL: "/api",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && !window.location.pathname.startsWith("/login")) {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_META_KEY);
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export function extractErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data;
    if (typeof data?.error === "string") return data.error;
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail.map((d: { message?: string; msg?: string }) => d.message || d.msg || JSON.stringify(d)).join("; ");
    }
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return "Unexpected error";
}
