import { ArrowRight, Menu } from "lucide-react";

interface WelcomeScreenProps {
  isCreating: boolean;
  errorMessage: string | null;
  onStartConversation: () => void;
  onOpenMobileSidebar: () => void;
  onDismissError: () => void;
}

export function WelcomeScreen({
  isCreating,
  errorMessage,
  onStartConversation,
  onOpenMobileSidebar,
  onDismissError,
}: WelcomeScreenProps) {
  return (
    <div className="relative flex h-full flex-1 flex-col bg-[#F7F3EE]">
      {/* Minimal mobile menu trigger */}
      <div className="flex items-center px-4 py-3 lg:hidden">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          aria-label="Open conversation list"
          className="rounded-xl p-2 text-[#5B524A] hover:bg-[#ECE4DA]"
        >
          <Menu className="h-5 w-5" />
        </button>
      </div>

      {/* Warm centered welcome sanctuary */}
      <main className="flex flex-1 flex-col items-center justify-center px-6 pb-12">
        <div className="relative w-full max-w-xl text-center">
          {/* Soft ambient sage warmth behind heading */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-16 left-1/2 -z-0 h-56 w-56 -translate-x-1/2 rounded-full bg-[#5F7A6E]/10 blur-3xl"
          />

          <div className="relative z-10">
            <h1 className="font-serif text-4xl font-normal tracking-tight text-[#2E2A26] sm:text-5xl">
              SoulConnect
            </h1>

            <p className="mt-4 font-serif text-lg leading-relaxed text-[#5D544C] italic sm:text-xl">
              A place where you are heard.
              <br />
              A place where you meet yourself.
            </p>

            <div className="mx-auto my-8 h-px w-12 bg-[#D7CEC2]" />

            <p className="mx-auto max-w-md text-base leading-7 text-[#49423B]">
              Hey, I&apos;m here. You can talk about whatever is on your mind.
              No pressure to have the right words.
            </p>

            {errorMessage && (
              <div
                role="alert"
                className="mx-auto mt-6 flex max-w-md items-start justify-between gap-3 rounded-xl border border-[#DEC9C2] bg-[#FAF2EF] px-4 py-3 text-left text-sm text-[#6B3F33]"
              >
                <span>{errorMessage}</span>
                <button
                  type="button"
                  onClick={onDismissError}
                  className="shrink-0 text-xs font-medium underline underline-offset-2"
                >
                  Dismiss
                </button>
              </div>
            )}

            <div className="mt-9">
              <button
                type="button"
                onClick={onStartConversation}
                disabled={isCreating}
                className="inline-flex items-center gap-2.5 rounded-full bg-[#5F7A6E] px-7 py-3.5 text-sm font-medium text-[#FCF9F5] shadow-[0_6px_18px_rgba(95,122,110,0.22)] transition-all hover:bg-[#4F685D] hover:shadow-[0_8px_22px_rgba(95,122,110,0.28)] focus:ring-2 focus:ring-[#5F7A6E]/40 focus:ring-offset-2 focus:ring-offset-[#F7F3EE] focus:outline-none disabled:cursor-not-allowed disabled:opacity-65"
              >
                <span>
                  {isCreating ? "Opening a quiet space..." : "Start a conversation"}
                </span>
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      </main>

      <footer className="px-6 pb-6 text-center text-xs leading-relaxed text-[#82776C]">
        SoulConnect is an AI companion, not a licensed therapist or a substitute for human support.
      </footer>
    </div>
  );
}
