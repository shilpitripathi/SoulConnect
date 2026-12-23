/**
 * Dedicated API service layer for the SoulConnect FastAPI backend.
 *
 * Uses opaque Bearer session tokens issued by `/api/v1/auth/register` or
 * `/api/v1/auth/login` (Argon2id password hashing on the backend).
 * Never holds server secrets or Gemini API keys.
 */

import type {
  AuthSessionResponse,
  AuthUser,
  ChatMessageSendRequest,
  ChatTurnResponse,
  Conversation,
  ConversationCreateRequest,
  ConversationDetail,
  GoogleAuthRequest,
  LoginRequest,
  PaginatedResponse,
  RegisterRequest,
} from "../types/chat";

function normalizeApiBaseUrl(rawUrl: string): string {
  const trimmed = rawUrl.trim().replace(/\/+$/, "");
  // Guard against accidental `/api/v1` suffix in VITE_API_BASE_URL causing duplicate paths.
  return trimmed.replace(/\/api\/v1$/i, "");
}

const API_BASE_URL = normalizeApiBaseUrl(import.meta.env.VITE_API_BASE_URL ?? "");
const API_PREFIX = "/api/v1";
const AUTH_SESSION_STORAGE_KEY = "soulconnect.auth_session";

interface StoredAuthSession {
  token: string;
  expiresAt: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly isNetworkError: boolean;

  constructor(message: string, status = 0, isNetworkError = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

function buildUrl(path: string): string {
  if (!API_BASE_URL) {
    throw new ApiError(
      "Backend URL is not configured. Set VITE_API_BASE_URL in your environment.",
      0,
      false,
    );
  }
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${API_PREFIX}${normalizedPath}`;
}

function readStoredAuthSession(): StoredAuthSession | null {
  try {
    const raw = window.localStorage.getItem(AUTH_SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredAuthSession>;
    if (
      typeof parsed.token !== "string" ||
      !parsed.token.trim() ||
      typeof parsed.expiresAt !== "string"
    ) {
      return null;
    }
    const expiresMs = Date.parse(parsed.expiresAt);
    if (!Number.isFinite(expiresMs) || expiresMs <= Date.now()) {
      window.localStorage.removeItem(AUTH_SESSION_STORAGE_KEY);
      return null;
    }
    return { token: parsed.token, expiresAt: parsed.expiresAt };
  } catch {
    return null;
  }
}

function saveAuthSession(session: StoredAuthSession): void {
  try {
    window.localStorage.setItem(
      AUTH_SESSION_STORAGE_KEY,
      JSON.stringify(session),
    );
  } catch {
    // Ignore storage quota / private-mode write errors.
  }
}

export function clearAuthSession(): void {
  try {
    window.localStorage.removeItem(AUTH_SESSION_STORAGE_KEY);
  } catch {
    // Ignore storage errors on clear.
  }
}

export function hasStoredAuthSession(): boolean {
  return readStoredAuthSession() !== null;
}

async function parseErrorDetail(response: Response): Promise<string> {
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload?.detail === "string" && payload.detail.trim()) {
        return payload.detail;
      }
      if (Array.isArray(payload?.detail) && payload.detail.length > 0) {
        const first = payload.detail[0] as { msg?: unknown };
        if (typeof first?.msg === "string" && first.msg.trim()) {
          return first.msg;
        }
      }
    } catch {
      // Fall through to status-specific friendly fallback.
    }
  }

  if (response.status === 401) {
    return "Authentication required. Please log in.";
  }
  if (response.status === 403) {
    return "Access denied.";
  }
  if (response.status === 404) return "That conversation could not be found.";
  if (response.status === 409) {
    return "An account with this email already exists.";
  }
  if (response.status === 422) return "Please check your input and try again.";
  if (response.status === 429) {
    return "SoulConnect is catching its breath. Please try again in a moment.";
  }
  if (response.status === 502) {
    return "The backend could not reach the AI service right now. Please try again shortly.";
  }
  if (response.status === 503) {
    return "The AI service is currently unavailable. Please check backend configuration.";
  }
  if (response.status === 504) {
    return "The response took too long. Your message was saved—please try again.";
  }
  if (response.status >= 500) {
    return "Something went wrong on the server. Please try again shortly.";
  }
  return `Request failed (${response.status}).`;
}

interface RequestOptions {
  requiresAuth?: boolean;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {},
): Promise<T> {
  const { requiresAuth = true } = options;
  const url = buildUrl(path);
  const headers: Record<string, string> = {
    ...(init.body ? { "Content-Type": "application/json" } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };

  if (requiresAuth) {
    const stored = readStoredAuthSession();
    if (!stored) {
      throw new ApiError("Please log in to continue.", 401, false);
    }
    headers.Authorization = `Bearer ${stored.token}`;
  }

  let response: Response;
  try {
    response = await fetch(url, { ...init, headers });
  } catch {
    throw new ApiError(
      "Unable to reach SoulConnect right now. The backend may be waking up or unreachable—please try again in a moment.",
      0,
      true,
    );
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response);
    throw new ApiError(detail, response.status, false);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    throw new ApiError(
      "Unexpected response from the server. Please verify VITE_API_BASE_URL points to the FastAPI backend.",
      response.status,
      false,
    );
  }

  return (await response.json()) as T;
}

// --- Authentication ---

export async function register(
  payload: RegisterRequest,
): Promise<AuthSessionResponse> {
  const session = await request<AuthSessionResponse>(
    "/auth/register",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    { requiresAuth: false },
  );
  saveAuthSession({
    token: session.access_token,
    expiresAt: session.expires_at,
  });
  return session;
}

export async function login(
  payload: LoginRequest,
): Promise<AuthSessionResponse> {
  const session = await request<AuthSessionResponse>(
    "/auth/login",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    { requiresAuth: false },
  );
  saveAuthSession({
    token: session.access_token,
    expiresAt: session.expires_at,
  });
  return session;
}

export async function loginWithGoogle(
  payload: GoogleAuthRequest,
): Promise<AuthSessionResponse> {
  const session = await request<AuthSessionResponse>(
    "/auth/google",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    { requiresAuth: false },
  );
  saveAuthSession({
    token: session.access_token,
    expiresAt: session.expires_at,
  });
  return session;
}

export function getCurrentUser(): Promise<AuthUser> {
  return request<AuthUser>("/auth/me", { method: "GET" });
}

export async function logout(): Promise<void> {
  const stored = readStoredAuthSession();
  try {
    if (stored) {
      await request<void>("/auth/logout", { method: "POST" });
    }
  } finally {
    clearAuthSession();
  }
}

// --- Conversations (authenticated) ---

export function listConversations(
  limit = 50,
  offset = 0,
): Promise<PaginatedResponse<Conversation>> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return request<PaginatedResponse<Conversation>>(
    `/conversations?${params.toString()}`,
  );
}

export function createConversation(
  payload: ConversationCreateRequest = {},
): Promise<Conversation> {
  return request<Conversation>("/conversations", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getConversation(
  conversationId: string,
  limit = 100,
  offset = 0,
): Promise<ConversationDetail> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return request<ConversationDetail>(
    `/conversations/${encodeURIComponent(conversationId)}?${params.toString()}`,
  );
}

export function sendMessage(
  conversationId: string,
  payload: ChatMessageSendRequest,
): Promise<ChatTurnResponse> {
  return request<ChatTurnResponse>(
    `/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return request<void>(`/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
  });
}
