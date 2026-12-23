import { useCallback, useEffect, useState } from "react";

import { AuthPage } from "./components/AuthPage";
import { ChatView } from "./components/ChatView";
import { HomePage } from "./components/HomePage";
import { Sidebar } from "./components/Sidebar";
import { WelcomeScreen } from "./components/WelcomeScreen";
import {
  ApiError,
  clearAuthSession,
  createConversation,
  deleteConversation,
  getConversation,
  getCurrentUser,
  hasStoredAuthSession,
  listConversations,
  logout,
  sendMessage,
} from "./lib/api";
import type { AuthUser, Conversation, Message } from "./types/chat";

const MOCK_PREFIX = "[MOCK AI - DEVELOPMENT ONLY]";

function extractErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

export function App() {
  const [view, setView] = useState<"home" | "auth" | "chat">("home");
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [isCheckingAuth, setIsCheckingAuth] = useState(() =>
    hasStoredAuthSession(),
  );

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [activeConversation, setActiveConversation] =
    useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);

  const [draft, setDraft] = useState("");
  const [pendingUserText, setPendingUserText] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [isMockActive, setIsMockActive] = useState(false);

  const [actionError, setActionError] = useState<string | null>(null);
  const [isSidebarOpenMobile, setIsSidebarOpenMobile] = useState(false);

  const resetChatState = useCallback(() => {
    setConversations([]);
    setActiveConversation(null);
    setMessages([]);
    setDraft("");
    setPendingUserText(null);
    setActionError(null);
    setListError(null);
    setIsMockActive(false);
    setIsSidebarOpenMobile(false);
  }, []);

  const handleUnauthorized = useCallback(() => {
    clearAuthSession();
    setAuthUser(null);
    resetChatState();
    setAuthNotice("Your session expired. Please sign in again.");
    setView("auth");
  }, [resetChatState]);

  const refreshConversations = useCallback(async () => {
    setIsLoadingList(true);
    setListError(null);
    try {
      const page = await listConversations(50, 0);
      setConversations(page.items);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      setListError(
        extractErrorMessage(
          error,
          "Could not load past conversations. Please try again.",
        ),
      );
    } finally {
      setIsLoadingList(false);
    }
  }, [handleUnauthorized]);

  // Restore existing authenticated session silently across page refreshes.
  useEffect(() => {
    if (!hasStoredAuthSession()) {
      setIsCheckingAuth(false);
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const user = await getCurrentUser();
        if (cancelled) return;
        setAuthUser(user);
        const page = await listConversations(50, 0);
        if (!cancelled) {
          setConversations(page.items);
        }
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          clearAuthSession();
        }
      } finally {
        if (!cancelled) {
          setIsCheckingAuth(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  function handleOpenFromHome() {
    if (authUser) {
      setAuthNotice(null);
      setView("chat");
      void refreshConversations();
      return;
    }
    setAuthNotice(null);
    setView("auth");
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  function handleAuthenticated(user: AuthUser) {
    setAuthUser(user);
    setAuthNotice(null);
    resetChatState();
    setView("chat");
    void refreshConversations();
  }

  async function handleLogout() {
    try {
      await logout();
    } catch {
      // Token is already cleared locally in api.ts finally block.
    }
    setAuthUser(null);
    setAuthNotice(null);
    resetChatState();
    setView("home");
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  async function handleStartConversation() {
    if (!authUser) {
      setView("auth");
      return;
    }
    setView("chat");
    setIsCreating(true);
    setActionError(null);
    try {
      const created = await createConversation({});
      setConversations((prev) => [
        created,
        ...prev.filter((item) => item.id !== created.id),
      ]);
      setActiveConversation(created);
      setMessages([]);
      setDraft("");
      setPendingUserText(null);
      setIsMockActive(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      setActionError(
        extractErrorMessage(
          error,
          "Could not start a new conversation. Please check that the backend is running.",
        ),
      );
    } finally {
      setIsCreating(false);
    }
  }

  async function handleSelectConversation(conversationId: string) {
    setActionError(null);
    setPendingUserText(null);
    setIsLoadingMessages(true);
    const existing = conversations.find((c) => c.id === conversationId) ?? null;
    if (existing) {
      setActiveConversation(existing);
    }

    try {
      const detail = await getConversation(conversationId, 100, 0);
      setActiveConversation({
        id: detail.id,
        user_id: detail.user_id,
        title: detail.title,
        created_at: detail.created_at,
        updated_at: detail.updated_at,
      });
      setMessages(detail.messages);
      setIsMockActive(
        detail.messages.some(
          (msg) =>
            msg.role === "assistant" && msg.content.startsWith(MOCK_PREFIX),
        ),
      );
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      setActionError(
        extractErrorMessage(
          error,
          "Could not open that conversation. Please try again.",
        ),
      );
      if (!existing) {
        setActiveConversation(null);
        setMessages([]);
      }
    } finally {
      setIsLoadingMessages(false);
    }
  }

  async function handleSend() {
    if (!activeConversation) return;
    const content = draft.trim();
    if (!content) return;

    const conversationId = activeConversation.id;
    setActionError(null);
    setDraft("");
    setPendingUserText(content);
    setIsSending(true);

    try {
      const turn = await sendMessage(conversationId, { content });
      setMessages((prev) => [
        ...prev,
        turn.user_message,
        turn.assistant_message,
      ]);
      setIsMockActive(turn.is_mock_response);
      setPendingUserText(null);

      const updatedTimestamp = turn.assistant_message.created_at;
      setActiveConversation((prev) =>
        prev && prev.id === conversationId
          ? { ...prev, updated_at: updatedTimestamp }
          : prev,
      );
      setConversations((prev) => {
        const updated = prev.map((item) =>
          item.id === conversationId
            ? { ...item, updated_at: updatedTimestamp }
            : item,
        );
        return [...updated].sort(
          (a, b) =>
            new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
        );
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      const message = extractErrorMessage(
        error,
        "Your message couldn't be sent. Please try again.",
      );
      setActionError(message);
      setPendingUserText(null);

      if (
        error instanceof ApiError &&
        (error.status === 502 || error.status === 504 || error.status === 429)
      ) {
        try {
          const detail = await getConversation(conversationId, 100, 0);
          setMessages(detail.messages);
        } catch {
          setDraft(content);
        }
      } else {
        setDraft(content);
      }
    } finally {
      setIsSending(false);
    }
  }

  async function handleDeleteConversation(conversationId: string) {
    setDeletingId(conversationId);
    setActionError(null);
    try {
      await deleteConversation(conversationId);
      setConversations((prev) =>
        prev.filter((item) => item.id !== conversationId),
      );
      if (activeConversation?.id === conversationId) {
        setActiveConversation(null);
        setMessages([]);
        setDraft("");
        setPendingUserText(null);
        setIsMockActive(false);
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
        return;
      }
      setActionError(
        extractErrorMessage(
          error,
          "Could not delete that conversation. Please try again.",
        ),
      );
    } finally {
      setDeletingId(null);
    }
  }

  function handleGoHome() {
    setActiveConversation(null);
    setMessages([]);
    setDraft("");
    setPendingUserText(null);
    setActionError(null);
    setIsMockActive(false);
    setIsSidebarOpenMobile(false);
    setView("home");
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  if (view === "home") {
    return (
      <HomePage
        isStarting={isCheckingAuth}
        onBeginConversation={handleOpenFromHome}
      />
    );
  }

  if (view === "auth" || !authUser) {
    return (
      <AuthPage
        initialNotice={authNotice}
        onAuthenticated={handleAuthenticated}
        onBackHome={handleGoHome}
      />
    );
  }

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[#F7F3EE]">
      <Sidebar
        conversations={conversations}
        activeConversationId={activeConversation?.id ?? null}
        currentUser={authUser}
        isLoading={isLoadingList}
        loadError={listError}
        isOpenMobile={isSidebarOpenMobile}
        isCreating={isCreating}
        deletingId={deletingId}
        onCloseMobile={() => setIsSidebarOpenMobile(false)}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onNewConversation={() => void handleStartConversation()}
        onDeleteConversation={(id) => void handleDeleteConversation(id)}
        onRetryLoad={() => void refreshConversations()}
        onGoHome={handleGoHome}
        onLogout={() => void handleLogout()}
      />

      {activeConversation ? (
        <ChatView
          conversation={activeConversation}
          messages={messages}
          pendingUserText={pendingUserText}
          draft={draft}
          isLoadingMessages={isLoadingMessages}
          isSending={isSending}
          isMockActive={isMockActive}
          errorMessage={actionError}
          onDraftChange={setDraft}
          onSend={() => void handleSend()}
          onNewConversation={() => void handleStartConversation()}
          onOpenMobileSidebar={() => setIsSidebarOpenMobile(true)}
          onDismissError={() => setActionError(null)}
        />
      ) : (
        <WelcomeScreen
          isCreating={isCreating}
          errorMessage={actionError}
          onStartConversation={() => void handleStartConversation()}
          onOpenMobileSidebar={() => setIsSidebarOpenMobile(true)}
          onDismissError={() => setActionError(null)}
        />
      )}
    </div>
  );
}

export default App;
