import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";
import { Menu, Plus, Send, X } from "lucide-react";

import { getConversationLabel } from "../lib/format";
import type { Conversation, Message } from "../types/chat";
import { MessageBubble } from "./MessageBubble";

const MAX_MESSAGE_LENGTH = 10000;

interface ChatViewProps {
  conversation: Conversation;
  messages: Message[];
  pendingUserText: string | null;
  draft: string;
  isLoadingMessages: boolean;
  isSending: boolean;
  isMockActive: boolean;
  errorMessage: string | null;
  onDraftChange: (value: string) => void;
  onSend: () => void;
  onNewConversation: () => void;
  onOpenMobileSidebar: () => void;
  onDismissError: () => void;
}

export function ChatView({
  conversation,
  messages,
  pendingUserText,
  draft,
  isLoadingMessages,
  isSending,
  isMockActive,
  errorMessage,
  onDraftChange,
  onSend,
  onNewConversation,
  onOpenMobileSidebar,
  onDismissError,
}: ChatViewProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, pendingUserText, isSending]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [draft]);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [conversation.id]);

  const trimmedDraft = draft.trim();
  const canSend =
    trimmedDraft.length > 0 &&
    trimmedDraft.length <= MAX_MESSAGE_LENGTH &&
    !isSending &&
    !isLoadingMessages;

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (canSend) {
      onSend();
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      if (canSend) {
        onSend();
      }
    }
  }

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col bg-[#F7F3EE]">
      {/* Minimal calm header */}
      <header className="flex items-center justify-between gap-3 border-b border-[#E6DED3] bg-[#F7F3EE]/90 px-4 py-3 backdrop-blur-sm sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            onClick={onOpenMobileSidebar}
            aria-label="Open conversation list"
            className="rounded-xl p-2 text-[#5B524A] hover:bg-[#ECE4DA] lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0">
            <h2 className="truncate font-serif text-lg font-medium text-[#2E2A26]">
              {getConversationLabel(conversation)}
            </h2>
          </div>
          {isMockActive && (
            <span
              title="Backend AI_PROVIDER is currently set to mock"
              className="hidden shrink-0 rounded-full border border-[#DFD2BE] bg-[#F5EDE1] px-2.5 py-0.5 text-[11px] font-medium text-[#755E3D] sm:inline-flex"
            >
              Development preview
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onNewConversation}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[#DCD2C6] bg-[#FCF9F5] px-3 py-1.5 text-xs font-medium text-[#463F39] transition-colors hover:border-[#5F7A6E]/45 hover:bg-white"
        >
          <Plus className="h-3.5 w-3.5 text-[#5F7A6E]" />
          <span className="hidden sm:inline">New</span>
        </button>
      </header>

      {/* Scrollable conversation thread */}
      <div className="soft-scroll flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        <div className="mx-auto flex max-w-3xl flex-col space-y-5">
          {isLoadingMessages ? (
            <div className="space-y-4 py-8">
              <div className="ml-auto h-12 w-2/3 animate-pulse rounded-2xl bg-[#EAE2D8]" />
              <div className="h-16 w-3/4 animate-pulse rounded-2xl bg-[#EFE9E1]" />
            </div>
          ) : messages.length === 0 && !pendingUserText ? (
            <div className="py-12 text-center sm:py-16">
              <span
                aria-hidden="true"
                className="mx-auto mb-5 flex h-12 w-12 items-center justify-center rounded-full bg-[#A8B9A0]/20 p-1.5"
              >
                <img
                  src="/images/soulconnect-logo.png"
                  alt=""
                  width={36}
                  height={36}
                  className="h-full w-full object-contain select-none"
                />
              </span>
              <p className="font-serif text-xl text-[#2E2A26]">
                A quiet place to begin
              </p>
              <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-[#655C53]">
                Hey, I&apos;m here. You can talk about whatever is on your mind.
                No pressure to have the right words.
              </p>
            </div>
          ) : (
            messages.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))
          )}

          {pendingUserText && (
            <div className="flex justify-end">
              <div className="max-w-[85%] sm:max-w-[75%]">
                <div className="rounded-2xl rounded-br-sm bg-[#EAE2D8]/85 px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap text-[#2E2A26]">
                  {pendingUserText}
                </div>
                <p className="mt-1 pr-1 text-right text-[11px] text-[#8E8276]">
                  Sending...
                </p>
              </div>
            </div>
          )}

          {isSending && (
            <div className="flex items-start gap-3" aria-live="polite">
              <span
                aria-hidden="true"
                className="mt-1.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#A8B9A0]/20 p-1"
              >
                <img
                  src="/images/soulconnect-logo.png"
                  alt=""
                  width={20}
                  height={20}
                  className="h-full w-full object-contain select-none"
                />
              </span>
              <div className="rounded-2xl rounded-tl-sm border border-[#EAE2D8] bg-[#FFFDF9] px-4 py-3.5 shadow-[0_1px_2px_rgba(46,42,38,0.03)]">
                <div className="flex items-center gap-1.5" aria-label="SoulConnect is responding">
                  <span className="typing-dot h-1.5 w-1.5 rounded-full bg-[#5F7A6E]" />
                  <span className="typing-dot h-1.5 w-1.5 rounded-full bg-[#5F7A6E]" />
                  <span className="typing-dot h-1.5 w-1.5 rounded-full bg-[#5F7A6E]" />
                </div>
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Error banner + Composer */}
      <div className="border-t border-[#E6DED3] bg-[#F7F3EE] px-4 pt-3 pb-4 sm:px-6">
        <div className="mx-auto max-w-3xl">
          {errorMessage && (
            <div
              role="alert"
              className="mb-3 flex items-start justify-between gap-3 rounded-xl border border-[#DEC9C2] bg-[#FAF2EF] px-4 py-2.5 text-sm text-[#6B3F33]"
            >
              <span className="leading-relaxed">{errorMessage}</span>
              <button
                type="button"
                onClick={onDismissError}
                aria-label="Dismiss error"
                className="rounded p-0.5 text-[#6B3F33] hover:bg-[#EFE0DB]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}

          <form
            onSubmit={handleSubmit}
            className="flex items-end gap-2 rounded-2xl border border-[#DDD4C8] bg-[#FCF9F5] px-3 py-2 shadow-[0_2px_10px_rgba(46,42,38,0.04)] focus-within:border-[#5F7A6E]/60 focus-within:ring-2 focus-within:ring-[#5F7A6E]/15"
          >
            <textarea
              ref={textareaRef}
              rows={1}
              value={draft}
              onChange={(event) => onDraftChange(event.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isSending || isLoadingMessages}
              placeholder="Write whatever is on your mind..."
              aria-label="Message SoulConnect"
              className="soft-scroll max-h-40 min-h-[28px] flex-1 resize-none bg-transparent py-1.5 text-[15px] leading-relaxed text-[#2E2A26] placeholder:text-[#968A7E] focus:outline-none disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={!canSend}
              aria-label="Send message"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#5F7A6E] text-[#FCF9F5] transition-colors hover:bg-[#4F685D] focus:ring-2 focus:ring-[#5F7A6E]/40 focus:outline-none disabled:cursor-not-allowed disabled:bg-[#CFC6BA] disabled:text-[#F5F0EA]"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>

          <p className="mt-2 text-center text-[11px] text-[#8B7F74]">
            Enter to send · Shift+Enter for a new line · SoulConnect is an AI companion, not a therapist.
          </p>
        </div>
      </div>
    </div>
  );
}
