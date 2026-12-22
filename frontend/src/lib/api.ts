/**
 * Dedicated API service layer for the SoulConnect FastAPI backend.
 *
 * Uses VITE_API_BASE_URL from the environment and NEVER holds secrets or
 * Gemini API keys. All intelligence and persistence remain on the backend.
 */

import type {
  ChatMessageSendRequest,
  ChatTurnResponse,
  Conversation,
  ConversationCreateRequest,
  ConversationDetail,
  PaginatedResponse,
} from "../types/chat";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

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
      "Backend URL is not configured. Set VITE_API_BASE_URL in frontend/.env.",
      0,
      false,
    );
  }
  return `${API_BASE_URL}${path}`;
}

async function parseErrorDetail(response: Response): Promise<string> {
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
    // Response was not JSON; fall through to friendly status fallback.
  }

  if (response.status === 404) return "That conversation could not be found.";
  if (response.status === 422) return "Please check your message and try again.";
  if (response.status === 429) return "SoulConnect is catching its breath. Please try again in a moment.";
  if (response.status === 503) return "The AI service is currently unavailable. Please check backend configuration.";
  if (response.status === 504) return "The response took too long. Your message was saved—please try again.";
  if (response.status >= 500) return "Something went wrong on the server. Please try again shortly.";
  return `Request failed (${response.status}).`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = buildUrl(path);
  let response: Response;

  try {
    response = await fetch(url, {
      ...init,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(
      "Unable to reach SoulConnect right now. Make sure the backend server is running and try again.",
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

  return (await response.json()) as T;
}

export function listConversations(
  limit = 50,
  offset = 0,
): Promise<PaginatedResponse<Conversation>> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return request<PaginatedResponse<Conversation>>(
    `/api/v1/conversations?${params.toString()}`,
  );
}

export function createConversation(
  payload: ConversationCreateRequest = {},
): Promise<Conversation> {
  return request<Conversation>("/api/v1/conversations", {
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
    `/api/v1/conversations/${encodeURIComponent(conversationId)}?${params.toString()}`,
  );
}

export function sendMessage(
  conversationId: string,
  payload: ChatMessageSendRequest,
): Promise<ChatTurnResponse> {
  return request<ChatTurnResponse>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return request<void>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    {
      method: "DELETE",
    },
  );
}
