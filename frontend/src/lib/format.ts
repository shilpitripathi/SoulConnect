import type { Conversation } from "../types/chat";

export function formatRelativeDate(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "";

  const now = new Date();
  const isToday = date.toDateString() === now.toDateString();

  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const isYesterday = date.toDateString() === yesterday.toDateString();

  if (isToday) {
    return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }
  if (isYesterday) {
    return "Yesterday";
  }
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function formatMessageTime(isoDate: string): string {
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function getConversationLabel(conversation: Conversation): string {
  if (conversation.title && conversation.title.trim()) {
    return conversation.title.trim();
  }
  const date = new Date(conversation.created_at);
  if (Number.isNaN(date.getTime())) return "Quiet conversation";
  const shortDate = date.toLocaleDateString([], { month: "short", day: "numeric" });
  return `Conversation · ${shortDate}`;
}
