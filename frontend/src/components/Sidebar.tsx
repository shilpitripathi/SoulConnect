import { useState } from "react";
import { LogOut, MessageCircle, Plus, RefreshCw, Trash2, X } from "lucide-react";

import { formatRelativeDate, getConversationLabel } from "../lib/format";
import type { AuthUser, Conversation } from "../types/chat";

interface SidebarProps {
  conversations: Conversation[];
  activeConversationId: string | null;
  currentUser: AuthUser | null;
  isLoading: boolean;
  loadError: string | null;
  isOpenMobile: boolean;
  isCreating: boolean;
  deletingId: string | null;
  onCloseMobile: () => void;
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onDeleteConversation: (id: string) => void;
  onRetryLoad: () => void;
  onGoHome: () => void;
  onLogout: () => void;
}

export function Sidebar({
  conversations,
  activeConversationId,
  currentUser,
  isLoading,
  loadError,
  isOpenMobile,
  isCreating,
  deletingId,
  onCloseMobile,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  onRetryLoad,
  onGoHome,
  onLogout,
}: SidebarProps) {
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const sidebarContent = (
    <aside className="flex h-full w-72 flex-col border-r border-[#E6DED3] bg-[#F2ECE4]">
      {/* Brand header */}
      <div className="flex items-center justify-between px-5 pt-5 pb-4">
        <button
          type="button"
          onClick={() => {
            onGoHome();
            onCloseMobile();
          }}
          className="group flex items-center gap-2.5 text-left focus:outline-none"
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#A8B9A0]/20 p-1 transition-colors group-hover:bg-[#A8B9A0]/30">
            <img
              src="/images/soulconnect-logo.png"
              alt=""
              aria-hidden="true"
              width={28}
              height={28}
              className="h-full w-full object-contain select-none"
            />
          </span>
          <span className="font-serif text-xl font-medium tracking-tight text-[#2E2A26]">
            SoulConnect
          </span>
        </button>

        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close conversation list"
          className="rounded-lg p-1.5 text-[#6B6259] hover:bg-[#E7DFD5] lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* New conversation button */}
      <div className="px-4 pb-4">
        <button
          type="button"
          onClick={() => {
            onNewConversation();
            onCloseMobile();
          }}
          disabled={isCreating}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#D9CFC2] bg-[#FCF9F5] px-4 py-2.5 text-sm font-medium text-[#2E2A26] shadow-[0_1px_2px_rgba(46,42,38,0.04)] transition-colors hover:border-[#5F7A6E]/45 hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Plus className="h-4 w-4 text-[#5F7A6E]" />
          <span>{isCreating ? "Starting..." : "New conversation"}</span>
        </button>
      </div>

      {/* Conversation list */}
      <div className="soft-scroll flex-1 overflow-y-auto px-3 pb-4">
        <p className="px-2 pb-2 text-[11px] font-medium tracking-wider text-[#84786D] uppercase">
          Past conversations
        </p>

        {loadError && (
          <div className="mx-1 mb-3 rounded-xl border border-[#DEC9C2] bg-[#FAF2EF] p-3 text-xs text-[#6B3F33]">
            <p className="leading-relaxed">{loadError}</p>
            <button
              type="button"
              onClick={onRetryLoad}
              className="mt-2 inline-flex items-center gap-1.5 font-medium text-[#5A3429] underline-offset-2 hover:underline"
            >
              <RefreshCw className="h-3 w-3" />
              Try again
            </button>
          </div>
        )}

        {isLoading && conversations.length === 0 ? (
          <div className="space-y-2 px-1">
            {[0, 1, 2].map((key) => (
              <div
                key={key}
                className="h-12 animate-pulse rounded-xl bg-[#E8E0D6]/70"
              />
            ))}
          </div>
        ) : conversations.length === 0 && !loadError ? (
          <div className="px-3 py-6 text-center text-xs leading-relaxed text-[#7E7368]">
            Your past conversations will appear here once you begin.
          </div>
        ) : (
          <ul className="space-y-1">
            {conversations.map((conversation) => {
              const isActive = conversation.id === activeConversationId;
              const isConfirming = confirmDeleteId === conversation.id;
              const isDeleting = deletingId === conversation.id;

              return (
                <li key={conversation.id}>
                  <div
                    className={`group relative flex items-center rounded-xl transition-colors ${
                      isActive
                        ? "bg-[#FCF9F5] text-[#2E2A26] shadow-[0_1px_3px_rgba(46,42,38,0.06)]"
                        : "text-[#4D453E] hover:bg-[#EAE3DA]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setConfirmDeleteId(null);
                        onSelectConversation(conversation.id);
                        onCloseMobile();
                      }}
                      className="flex min-w-0 flex-1 items-start gap-2.5 px-3 py-2.5 text-left"
                    >
                      <MessageCircle
                        className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                          isActive ? "text-[#5F7A6E]" : "text-[#92867A]"
                        }`}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">
                          {getConversationLabel(conversation)}
                        </span>
                        <span className="block text-[11px] text-[#8A7E73]">
                          {formatRelativeDate(conversation.updated_at)}
                        </span>
                      </span>
                    </button>

                    {isConfirming ? (
                      <div className="flex items-center gap-1 pr-2">
                        <button
                          type="button"
                          disabled={isDeleting}
                          onClick={() => {
                            setConfirmDeleteId(null);
                            onDeleteConversation(conversation.id);
                          }}
                          className="rounded-md bg-[#8E4B3E] px-2 py-1 text-[11px] font-medium text-white hover:bg-[#7A3F34] disabled:opacity-60"
                        >
                          {isDeleting ? "..." : "Delete"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded-md px-1.5 py-1 text-[11px] text-[#6B6259] hover:bg-[#DFD6CB]"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(conversation.id)}
                        aria-label={`Delete ${getConversationLabel(conversation)}`}
                        className="mr-1.5 rounded-lg p-1.5 text-[#8A7E73] opacity-100 transition-opacity hover:bg-[#E1D8CC] hover:text-[#7A3F34] lg:opacity-0 lg:group-hover:opacity-100 lg:focus:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Account & Logout footer */}
      <div className="border-t border-[#E6DED3] px-4 py-3.5">
        {currentUser && (
          <div className="mb-2.5 flex items-center justify-between gap-2 px-1">
            <span className="truncate text-xs font-medium text-[#4D453E]">
              {currentUser.display_name || currentUser.email || "Signed in"}
            </span>
            <button
              type="button"
              onClick={() => {
                onCloseMobile();
                onLogout();
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-[#6B6259] transition-colors hover:bg-[#E7DFD5] hover:text-[#2E2A26]"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Log out</span>
            </button>
          </div>
        )}
        <p className="px-1 text-[11px] leading-relaxed text-[#7E7368]">
          Be heard. Be understood. Be yourself.
        </p>
      </div>
    </aside>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <div className="hidden h-full shrink-0 lg:block">{sidebarContent}</div>

      {/* Mobile slide-over drawer */}
      {isOpenMobile && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#2E2A26]/25 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-50 h-full shadow-xl">{sidebarContent}</div>
        </div>
      )}
    </>
  );
}
