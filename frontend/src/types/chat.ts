/**
 * TypeScript types matching the exact SoulConnect FastAPI schemas:
 * - backend/app/schemas/common.py
 * - backend/app/schemas/conversation.py
 * - backend/app/schemas/message.py
 */

export type MessageRole = "user" | "assistant" | "system";

export interface Message {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  created_at: string;
}

export interface Conversation {
  id: string;
  user_id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
  total_messages: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface ConversationCreateRequest {
  title?: string | null;
}

export interface ChatMessageSendRequest {
  content: string;
}

export interface ChatTurnResponse {
  conversation_id: string;
  user_message: Message;
  assistant_message: Message;
  ai_provider: string;
  is_mock_response: boolean;
}
