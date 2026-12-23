import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";

import { ApiError, login, loginWithGoogle, register } from "../lib/api";
import type { AuthUser } from "../types/chat";

interface GoogleCredentialResponse {
  credential?: string;
}

interface GoogleIdentityAccounts {
  id: {
    initialize: (config: {
      client_id: string;
      callback: (response: GoogleCredentialResponse) => void;
      auto_select?: boolean;
      cancel_on_tap_outside?: boolean;
    }) => void;
    renderButton: (
      parent: HTMLElement,
      options: {
        type?: "standard" | "icon";
        theme?: "outline" | "filled_blue" | "filled_black";
        size?: "large" | "medium" | "small";
        text?: "signin_with" | "signup_with" | "continue_with" | "signin";
        shape?: "rectangular" | "pill" | "circle" | "square";
        width?: number;
        logo_alignment?: "left" | "center";
      },
    ) => void;
  };
}

declare global {
  interface Window {
    google?: {
      accounts?: GoogleIdentityAccounts;
    };
  }
}

const GOOGLE_CLIENT_ID = (import.meta.env.VITE_GOOGLE_CLIENT_ID ?? "").trim();

interface AuthPageProps {
  initialNotice?: string | null;
  onAuthenticated: (user: AuthUser) => void;
  onBackHome: () => void;
}

export function AuthPage({
  initialNotice,
  onAuthenticated,
  onBackHome,
}: AuthPageProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(initialNotice ?? null);

  const googleButtonRef = useRef<HTMLDivElement | null>(null);
  const onAuthenticatedRef = useRef(onAuthenticated);
  onAuthenticatedRef.current = onAuthenticated;

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return;

    let cancelled = false;
    let timerId: number | undefined;
    let attempts = 0;

    const handleGoogleCredential = async (response: GoogleCredentialResponse) => {
      if (cancelled) return;
      const credential = response.credential?.trim();
      if (!credential) {
        setError("Google Sign-In did not return a valid token. Please try again.");
        return;
      }

      setError(null);
      setIsSubmitting(true);
      try {
        const session = await loginWithGoogle({ credential });
        if (!cancelled) {
          onAuthenticatedRef.current(session.user);
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof ApiError
              ? err.message
              : "Could not complete Google Sign-In. Please try again.",
          );
        }
      } finally {
        if (!cancelled) {
          setIsSubmitting(false);
        }
      }
    };

    const initializeGoogleButton = () => {
      if (cancelled) return;
      const container = googleButtonRef.current;
      const googleId = window.google?.accounts?.id;

      if (!container || !googleId) {
        attempts += 1;
        if (attempts < 40) {
          timerId = window.setTimeout(initializeGoogleButton, 150);
        }
        return;
      }

      googleId.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (res) => {
          void handleGoogleCredential(res);
        },
        auto_select: false,
        cancel_on_tap_outside: true,
      });

      container.innerHTML = "";
      const targetWidth = Math.max(240, Math.min(368, container.clientWidth || 320));
      googleId.renderButton(container, {
        type: "standard",
        theme: "outline",
        size: "large",
        text: "continue_with",
        shape: "pill",
        width: targetWidth,
        logo_alignment: "left",
      });
    };

    initializeGoogleButton();

    return () => {
      cancelled = true;
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
      }
    };
  }, []);

  function switchMode(next: "login" | "register") {
    setMode(next);
    setError(null);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (mode === "register" && password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (!password) {
      setError("Please enter your password.");
      return;
    }

    setIsSubmitting(true);
    try {
      const session =
        mode === "register"
          ? await register({
              email: trimmedEmail,
              password,
              display_name: displayName.trim() || null,
            })
          : await login({ email: trimmedEmail, password });
      onAuthenticated(session.user);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Could not sign in right now. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-dvh w-full flex-col bg-[#F5F0E8] text-[#303A34]">
      <header className="px-6 py-6 sm:px-10">
        <button
          type="button"
          onClick={onBackHome}
          className="inline-flex items-center gap-2 text-sm text-[#4E5A52] transition-colors hover:text-[#303A34]"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to home</span>
        </button>
      </header>

      <main className="flex flex-1 items-center justify-center px-6 pb-16">
        <div className="w-full max-w-md rounded-[2rem] border border-[#303A34]/10 bg-[#FFFFFF]/90 p-8 shadow-[0_20px_50px_rgba(48,58,52,0.06)] backdrop-blur-sm sm:p-10">
          <div className="flex flex-col items-center text-center">
            <img
              src="/images/soulconnect-logo.png"
              alt="SoulConnect"
              width={44}
              height={44}
              className="h-11 w-11 object-contain select-none"
            />
            <h1 className="mt-4 font-serif text-3xl font-normal tracking-[-0.02em] text-[#303A34]">
              {mode === "login" ? "Welcome back" : "Create your account"}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[#4E5A52]">
              {mode === "login"
                ? "Sign in to continue your conversations privately."
                : "Start your own private space with SoulConnect."}
            </p>
          </div>

          <div
            role="tablist"
            aria-label="Authentication mode"
            className="mt-7 grid grid-cols-2 rounded-full border border-[#303A34]/10 bg-[#F5F0E8] p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={`rounded-full py-2 text-sm font-medium transition-colors ${
                mode === "login"
                  ? "bg-[#FFFFFF] text-[#303A34] shadow-sm"
                  : "text-[#5B6860] hover:text-[#303A34]"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={`rounded-full py-2 text-sm font-medium transition-colors ${
                mode === "register"
                  ? "bg-[#FFFFFF] text-[#303A34] shadow-sm"
                  : "text-[#5B6860] hover:text-[#303A34]"
              }`}
            >
              Sign up
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="mt-5 rounded-xl border border-[#DEC9C2] bg-[#FAF2EF] px-4 py-3 text-sm text-[#6B3F33]"
            >
              {error}
            </div>
          )}

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
            {mode === "register" && (
              <div>
                <label
                  htmlFor="auth-name"
                  className="mb-1.5 block text-xs font-medium tracking-wide text-[#4E5A52]"
                >
                  Name (optional)
                </label>
                <input
                  id="auth-name"
                  type="text"
                  autoComplete="name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  disabled={isSubmitting}
                  placeholder="How should we address you?"
                  maxLength={100}
                  className="w-full rounded-xl border border-[#303A34]/15 bg-[#FCF9F5] px-4 py-3 text-sm text-[#303A34] placeholder:text-[#8E9690] focus:border-[#A8B9A0] focus:ring-2 focus:ring-[#A8B9A0]/30 focus:outline-none disabled:opacity-60"
                />
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="mb-1.5 block text-xs font-medium tracking-wide text-[#4E5A52]"
              >
                Email
              </label>
              <input
                id="auth-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={isSubmitting}
                placeholder="you@example.com"
                maxLength={320}
                className="w-full rounded-xl border border-[#303A34]/15 bg-[#FCF9F5] px-4 py-3 text-sm text-[#303A34] placeholder:text-[#8E9690] focus:border-[#A8B9A0] focus:ring-2 focus:ring-[#A8B9A0]/30 focus:outline-none disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="auth-password"
                className="mb-1.5 block text-xs font-medium tracking-wide text-[#4E5A52]"
              >
                Password
              </label>
              <input
                id="auth-password"
                type="password"
                autoComplete={mode === "register" ? "new-password" : "current-password"}
                required
                minLength={mode === "register" ? 8 : 1}
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={isSubmitting}
                placeholder={
                  mode === "register" ? "At least 8 characters" : "Enter your password"
                }
                className="w-full rounded-xl border border-[#303A34]/15 bg-[#FCF9F5] px-4 py-3 text-sm text-[#303A34] placeholder:text-[#8E9690] focus:border-[#A8B9A0] focus:ring-2 focus:ring-[#A8B9A0]/30 focus:outline-none disabled:opacity-60"
              />
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="mt-2 inline-flex w-full items-center justify-center gap-2 rounded-full bg-[#A8B9A0] px-6 py-3.5 text-sm font-medium text-[#303A34] shadow-[0_8px_22px_rgba(48,58,52,0.10)] transition-all hover:bg-[#95A98C] focus:ring-2 focus:ring-[#303A34]/35 focus:ring-offset-2 focus:ring-offset-[#FFFFFF] focus:outline-none disabled:cursor-not-allowed disabled:opacity-65"
            >
              <span>
                {isSubmitting
                  ? mode === "register"
                    ? "Creating account..."
                    : "Signing in..."
                  : mode === "register"
                    ? "Create account"
                    : "Sign in"}
              </span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          {GOOGLE_CLIENT_ID && (
            <>
              <div className="my-6 flex items-center gap-3">
                <span className="h-px flex-1 bg-[#303A34]/10" />
                <span className="text-xs tracking-wide uppercase text-[#66736B]">
                  or
                </span>
                <span className="h-px flex-1 bg-[#303A34]/10" />
              </div>

              <div
                ref={googleButtonRef}
                aria-label="Continue with Google"
                className={`flex min-h-[44px] w-full justify-center ${
                  isSubmitting ? "pointer-events-none opacity-60" : ""
                }`}
              />
            </>
          )}

          <p className="mt-6 text-center text-xs leading-relaxed text-[#66736B]">
            Your conversations are private to your account.
          </p>
        </div>
      </main>
    </div>
  );
}
