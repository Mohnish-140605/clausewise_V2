interface ApiProblem {
  detail?: string;
  title?: string;
}

const AUTH_TOKEN_STORAGE_KEY = "clausewise_auth_token";

const apiBaseUrl =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8765/api/v1";

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getAuthToken(): string | null {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string): void {
  try {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

export function clearAuthToken(): void {
  try {
    window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

export function apiUrl(path: string): string {
  return `${apiBaseUrl}${path}`;
}

function buildAuthHeaders(init?: RequestInit): HeadersInit {
  const isMultipart = init?.body instanceof FormData;
  const token = getAuthToken();
  return {
    ...(isMultipart ? {} : { "Content-Type": "application/json" }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...init?.headers,
  };
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiUrl(path), {
    ...init,
    headers: buildAuthHeaders(init),
  });

  if (response.status === 401 && unauthorizedHandler && !path.startsWith("/auth/")) {
    unauthorizedHandler();
  }

  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const problem = (await response.json()) as ApiProblem;
      message = problem.detail ?? problem.title ?? message;
    } catch {
      message = response.statusText || message;
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export async function fetchAuthorizedBlobUrl(path: string): Promise<string> {
  const token = getAuthToken();
  const response = await fetch(apiUrl(path), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    throw new Error(`Could not load document (${response.status}).`);
  }
  const blob = await response.blob();
  return URL.createObjectURL(blob);
}
