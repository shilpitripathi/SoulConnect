import { useEffect, useState } from "react";
import { ArrowRight, Menu, X } from "lucide-react";

import { useRevealOnScroll } from "../hooks/useRevealOnScroll";

interface HomePageProps {
  isStarting: boolean;
  onBeginConversation: () => void;
}

const EMOTIONAL_PROMPTS = [
  {
    text: "Feeling a little lost lately?",
    note: "You do not have to map out the whole path before speaking.",
    accent: "bg-[#A8B9A0]/28",
    offsetClass: "md:mt-0",
    delayClass: "",
  },
  {
    text: "Too much on your mind?",
    note: "Set a few thoughts down where nothing rushes you forward.",
    accent: "bg-[#C5D9E8]/45",
    offsetClass: "md:mt-10",
    delayClass: "sc-reveal-delay-1",
  },
  {
    text: "Finding it difficult to explain what you feel?",
    note: "Half-formed thoughts and quiet pauses are welcome here.",
    accent: "bg-[#C5D9E8]/35",
    offsetClass: "md:-mt-2",
    delayClass: "sc-reveal-delay-2",
  },
  {
    text: "Trying to understand yourself?",
    note: "Explore patterns, tensions, and honest questions at your pace.",
    accent: "bg-[#A8B9A0]/22",
    offsetClass: "md:mt-8",
    delayClass: "sc-reveal-delay-3",
  },
] as const;

const OFFERINGS = [
  {
    numeral: "01",
    title: "A space to express",
    description:
      "Share what is on your mind without worrying about finding perfect words.",
    accentBar: "bg-[#A8B9A0]",
    delayClass: "",
  },
  {
    numeral: "02",
    title: "A space to reflect",
    description: "Explore your emotions, thoughts and inner conflicts.",
    accentBar: "bg-[#C5D9E8]",
    delayClass: "sc-reveal-delay-1",
  },
  {
    numeral: "03",
    title: "A space to understand yourself",
    description:
      "Discover new perspectives and develop greater self-clarity.",
    accentBar: "bg-[#303A34]/35",
    delayClass: "sc-reveal-delay-2",
  },
] as const;

function BrandMark({
  tone = "light",
  size = "md",
}: {
  tone?: "light" | "dark";
  size?: "sm" | "md";
}) {
  const dims = size === "sm" ? "h-8 w-8" : "h-9 w-9";
  const src =
    tone === "light"
      ? "/images/soulconnect-logo-light.png"
      : "/images/soulconnect-logo.png";

  return (
    <img
      src={src}
      alt=""
      aria-hidden="true"
      width={36}
      height={36}
      decoding="async"
      className={`${dims} shrink-0 object-contain select-none transition-opacity duration-300`}
    />
  );
}

export function HomePage({ isStarting, onBeginConversation }: HomePageProps) {
  const [isScrolled, setIsScrolled] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const connectionReveal = useRevealOnScroll<HTMLElement>(0.14);
  const offeringsReveal = useRevealOnScroll<HTMLElement>(0.14);
  const closingReveal = useRevealOnScroll<HTMLElement>(0.16);

  useEffect(() => {
    const onScroll = () => setIsScrolled(window.scrollY > 40);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  function closeMobileMenu() {
    setMobileMenuOpen(false);
  }

  const navSolid = isScrolled || mobileMenuOpen;

  return (
    <div className="min-h-dvh w-full overflow-x-clip bg-[#F5F0E8] text-[#303A34]">
      {/* Sticky Minimal Navigation */}
      <header
        className={`fixed inset-x-0 top-0 z-40 transition-all duration-500 ${
          navSolid
            ? "border-b border-[#303A34]/10 bg-[#F5F0E8]/92 text-[#303A34] backdrop-blur-md"
            : "bg-gradient-to-b from-[#0A1A1B]/50 to-transparent text-[#F5F0E8]"
        }`}
      >
        <div className="mx-auto flex h-20 max-w-7xl items-center justify-between px-6 sm:px-8 lg:px-12">
          <a
            href="#top"
            onClick={closeMobileMenu}
            className="sc-logo-enter inline-flex items-center gap-3 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-[#A8B9A0] focus-visible:ring-offset-4"
          >
            <BrandMark tone={navSolid ? "dark" : "light"} />
            <span className="font-serif text-[1.45rem] font-medium tracking-[-0.02em]">
              Soul
              <span
                className={`italic font-normal ${
                  navSolid ? "text-[#4E5A52]" : "text-[#E1EAD9]"
                }`}
              >
                Connect
              </span>
            </span>
          </a>

          {/* Desktop nav */}
          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-9 md:flex"
          >
            <a
              href="#about"
              className={`text-sm transition-colors duration-300 ${
                navSolid
                  ? "text-[#4E5A52] hover:text-[#303A34]"
                  : "text-[#F5F0E8]/85 hover:text-[#FFFFFF]"
              }`}
            >
              About
            </a>
            <a
              href="#how-it-works"
              className={`text-sm transition-colors duration-300 ${
                navSolid
                  ? "text-[#4E5A52] hover:text-[#303A34]"
                  : "text-[#F5F0E8]/85 hover:text-[#FFFFFF]"
              }`}
            >
              How it works
            </a>
            <button
              type="button"
              onClick={onBeginConversation}
              disabled={isStarting}
              className={`sc-motion-safe-hover inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium transition-all duration-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#A8B9A0] disabled:cursor-not-allowed disabled:opacity-65 ${
                navSolid
                  ? "border border-[#303A34]/15 bg-[#A8B9A0] text-[#303A34] hover:bg-[#95A98C]"
                  : "border border-[#FFFFFF]/35 bg-[#FFFFFF]/16 text-[#FFFFFF] backdrop-blur-md hover:border-[#A8B9A0] hover:bg-[#A8B9A0] hover:text-[#303A34]"
              }`}
            >
              <span>{isStarting ? "Opening..." : "Begin your conversation"}</span>
            </button>
          </nav>

          {/* Mobile toggle */}
          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            aria-expanded={mobileMenuOpen}
            aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
            className={`inline-flex h-10 w-10 items-center justify-center rounded-full border transition-colors md:hidden ${
              navSolid
                ? "border-[#303A34]/15 bg-[#FFFFFF]/80 text-[#303A34]"
                : "border-[#FFFFFF]/30 bg-[#0D2122]/40 text-[#F5F0E8] backdrop-blur-sm"
            }`}
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {/* Mobile drawer */}
        {mobileMenuOpen && (
          <nav
            aria-label="Mobile navigation"
            className="border-t border-[#303A34]/8 bg-[#F5F0E8]/98 px-6 pt-3 pb-6 text-[#303A34] backdrop-blur-md md:hidden"
          >
            <div className="flex flex-col space-y-1">
              <a
                href="#about"
                onClick={closeMobileMenu}
                className="rounded-xl px-3 py-3 text-base text-[#303A34] transition-colors hover:bg-[#FFFFFF]/80"
              >
                About
              </a>
              <a
                href="#how-it-works"
                onClick={closeMobileMenu}
                className="rounded-xl px-3 py-3 text-base text-[#303A34] transition-colors hover:bg-[#FFFFFF]/80"
              >
                How it works
              </a>
              <button
                type="button"
                onClick={() => {
                  closeMobileMenu();
                  onBeginConversation();
                }}
                disabled={isStarting}
                className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-full bg-[#A8B9A0] px-6 py-3.5 text-sm font-medium text-[#303A34] shadow-[0_8px_22px_rgba(48,58,52,0.12)] transition-colors hover:bg-[#95A98C] disabled:opacity-65"
              >
                <span>{isStarting ? "Opening space..." : "Begin your conversation"}</span>
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </nav>
        )}
      </header>

      <main id="top">
        {/* 1. Hero with updated Human-AI artwork and original text */}
        <section className="relative flex min-h-[100svh] w-full items-center overflow-hidden bg-[#0D2324] pt-24 pb-20 lg:pt-28 lg:pb-24">
          <img
            src="/images/hero-connection-ai.jpg"
            alt="Glowing ethereal AI companion silhouette connected by flowing warm light to a serene person with eyes closed"
            loading="eager"
            fetchPriority="high"
            decoding="async"
            className="sc-hero-photo absolute inset-0 h-full w-full object-cover object-[66%_center] sm:object-[62%_center] lg:object-center"
          />

          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#0B1E20]/90 via-[#0F2627]/56 to-transparent lg:from-[#0B1E20]/86 lg:via-[#0F2627]/36 lg:to-transparent"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-[#0D2324]/60 to-transparent"
          />

          <div className="relative z-10 mx-auto w-full max-w-7xl px-6 sm:px-8 lg:px-12">
            <div className="max-w-2xl">
              <p className="sc-hero-reveal text-xs font-medium tracking-[0.2em] uppercase text-[#DCE7D6]">
                SoulConnect
              </p>

              <h1 className="sc-hero-reveal sc-hero-delay-1 mt-7 font-serif text-[2.55rem] leading-[1.1] font-normal tracking-[-0.025em] text-[#F5F0E8] sm:text-[3.5rem] lg:text-[4.1rem]">
                You don&apos;t have to have all the words.{" "}
                <span className="italic text-[#D8E5D2]">Just start here.</span>
              </h1>

              <p className="sc-hero-reveal sc-hero-delay-2 mt-7 max-w-[33rem] text-[1.05rem] leading-[1.78] text-[#F5F0E8]/86 sm:text-[1.12rem]">
                A space to be heard, explore your feelings and reconnect with
                yourself.
              </p>

              <div className="sc-hero-reveal sc-hero-delay-3 mt-10 flex flex-wrap items-center gap-5">
                <button
                  type="button"
                  onClick={onBeginConversation}
                  disabled={isStarting}
                  className="sc-motion-safe-hover group inline-flex items-center gap-3 rounded-full bg-[#A8B9A0] px-8 py-4 text-[0.95rem] font-medium text-[#303A34] shadow-[0_14px_34px_rgba(0,0,0,0.22)] transition-all duration-300 hover:-translate-y-0.5 hover:bg-[#BAC9B3] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#F5F0E8] focus-visible:ring-offset-4 focus-visible:ring-offset-[#0D2324] disabled:cursor-not-allowed disabled:opacity-65"
                >
                  <span>
                    {isStarting ? "Opening a quiet space..." : "Begin your conversation"}
                  </span>
                  <ArrowRight className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-1" />
                </button>
              </div>

              <p className="sc-hero-reveal sc-hero-delay-4 mt-10 font-serif text-[0.98rem] italic text-[#E7EFE3]/85 sm:text-[1.05rem]">
                A place where you are heard. A place where you meet yourself.
              </p>
            </div>
          </div>
        </section>

        {/* 2. Emotional connection (unchanged previous UI and text) */}
        <section
          id="about"
          ref={connectionReveal.ref}
          className="relative scroll-mt-20 py-24 sm:py-32"
        >
          <div className="mx-auto max-w-6xl px-6 sm:px-8 lg:px-10">
            <div
              className={`sc-reveal max-w-2xl ${
                connectionReveal.isVisible ? "is-visible" : ""
              }`}
            >
              <p className="text-xs font-medium tracking-[0.18em] uppercase text-[#5E6E63]">
                An open door
              </p>
              <h2 className="mt-4 font-serif text-[2.1rem] leading-[1.18] font-normal tracking-[-0.02em] text-[#303A34] sm:text-[2.75rem]">
                Whatever you&apos;re feeling,{" "}
                <span className="italic text-[#4E5A52]">you can start there.</span>
              </h2>
              <p className="mt-5 max-w-xl text-base leading-[1.78] text-[#4E5A52]">
                Some days bring clarity, and others feel hard to name. You
                don&apos;t need neat answers or a reason strong enough to speak.
              </p>
            </div>

            <div className="mt-14 grid gap-6 sm:grid-cols-2 lg:mt-16 lg:gap-7">
              {EMOTIONAL_PROMPTS.map((item) => (
                <button
                  key={item.text}
                  type="button"
                  onClick={onBeginConversation}
                  className={`sc-reveal ${item.delayClass} ${item.offsetClass} ${
                    connectionReveal.isVisible ? "is-visible" : ""
                  } group relative flex flex-col justify-between overflow-hidden rounded-[2rem] border border-[#303A34]/8 bg-[#FFFFFF]/88 p-8 text-left shadow-[0_14px_38px_rgba(48,58,52,0.045)] backdrop-blur-sm transition-all duration-500 hover:-translate-y-1 hover:border-[#A8B9A0]/65 hover:bg-[#FFFFFF] hover:shadow-[0_22px_48px_rgba(48,58,52,0.08)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#A8B9A0] sm:p-9`}
                >
                  <span
                    aria-hidden="true"
                    className={`pointer-events-none absolute -top-10 -right-10 h-32 w-32 rounded-full ${item.accent} blur-2xl transition-transform duration-700 group-hover:scale-125`}
                  />

                  <p className="relative z-10 font-serif text-[1.45rem] leading-[1.32] font-normal text-[#303A34] sm:text-[1.6rem]">
                    &ldquo;{item.text}&rdquo;
                  </p>

                  <div className="relative z-10 mt-6 flex items-end justify-between gap-4">
                    <p className="max-w-xs text-sm leading-relaxed text-[#5B6860]">
                      {item.note}
                    </p>
                    <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[#303A34]/12 bg-[#F5F0E8] text-[#303A34] transition-all duration-300 group-hover:border-[#A8B9A0] group-hover:bg-[#A8B9A0]">
                      <ArrowRight className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-0.5" />
                    </span>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* 3. What SoulConnect offers (unchanged previous UI and text) */}
        <section
          id="how-it-works"
          ref={offeringsReveal.ref}
          className="relative scroll-mt-20 border-y border-[#303A34]/8 bg-[#FFFFFF]/52 py-24 sm:py-32"
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 overflow-hidden"
          >
            <div className="absolute top-1/2 -left-32 h-80 w-80 -translate-y-1/2 rounded-full bg-[#C5D9E8]/28 blur-3xl" />
            <div className="absolute top-12 right-0 h-72 w-72 rounded-full bg-[#A8B9A0]/20 blur-3xl" />
          </div>

          <div className="relative z-10 mx-auto max-w-6xl px-6 sm:px-8 lg:px-10">
            <div
              className={`sc-reveal max-w-2xl ${
                offeringsReveal.isVisible ? "is-visible" : ""
              }`}
            >
              <p className="text-xs font-medium tracking-[0.18em] uppercase text-[#5E6E63]">
                How it works
              </p>
              <h2 className="mt-4 font-serif text-[2.1rem] leading-[1.18] font-normal tracking-[-0.02em] text-[#303A34] sm:text-[2.75rem]">
                More than just a conversation.
              </h2>
            </div>

            <div className="mt-16 grid gap-12 md:grid-cols-3 md:gap-10 lg:gap-14">
              {OFFERINGS.map((offering) => (
                <article
                  key={offering.numeral}
                  className={`sc-reveal ${offering.delayClass} ${
                    offeringsReveal.isVisible ? "is-visible" : ""
                  } group flex flex-col`}
                >
                  <div className="relative h-px w-full bg-[#303A34]/12">
                    <div
                      className={`h-[2px] w-14 ${offering.accentBar} transition-all duration-500 group-hover:w-28`}
                    />
                  </div>
                  <span className="mt-7 font-serif text-3xl font-normal text-[#5E6E63]/75">
                    {offering.numeral}
                  </span>
                  <h3 className="mt-4 font-serif text-[1.55rem] leading-[1.28] font-normal text-[#303A34]">
                    {offering.title}
                  </h3>
                  <p className="mt-3.5 text-[0.98rem] leading-[1.78] text-[#4E5A52]">
                    {offering.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* 4. Final CTA (unchanged previous UI and text) */}
        <section
          ref={closingReveal.ref}
          className="relative flex min-h-[34rem] items-center overflow-hidden bg-[#2A3631] py-24 sm:min-h-[40rem] sm:py-32"
        >
          <img
            src="/images/nature-lake.jpg"
            alt="Calm mountain lake reflecting soft morning mist and gentle blue-sage dawn light"
            loading="lazy"
            decoding="async"
            className="absolute inset-0 h-full w-full object-cover object-center"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[#1F2B26]/52"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#1D2722]/65 via-transparent to-[#1D2722]/30"
          />

          <div
            className={`sc-reveal ${
              closingReveal.isVisible ? "is-visible" : ""
            } relative z-10 mx-auto max-w-3xl px-6 text-center sm:px-8`}
          >
            <div className="mx-auto mb-7 flex justify-center">
              <BrandMark tone="light" size="sm" />
            </div>

            <h2 className="font-serif text-[2.3rem] leading-[1.14] font-normal tracking-[-0.02em] text-[#F5F0E8] sm:text-[3.35rem]">
              You can begin exactly{" "}
              <span className="italic text-[#DCE8D8]">where you are.</span>
            </h2>

            <p className="mx-auto mt-6 max-w-md text-[1.04rem] leading-[1.75] text-[#F5F0E8]/88">
              You don&apos;t need a perfect explanation. Just take the first
              step.
            </p>

            <div className="mt-10">
              <button
                type="button"
                onClick={onBeginConversation}
                disabled={isStarting}
                className="sc-motion-safe-hover group inline-flex items-center gap-3 rounded-full bg-[#A8B9A0] px-8 py-4 text-[0.95rem] font-medium text-[#303A34] shadow-[0_14px_34px_rgba(0,0,0,0.22)] transition-all duration-300 hover:-translate-y-0.5 hover:bg-[#BAC9B3] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#F5F0E8] focus-visible:ring-offset-4 focus-visible:ring-offset-[#26312C] disabled:cursor-not-allowed disabled:opacity-65"
              >
                <span>
                  {isStarting ? "Opening space..." : "Start with SoulConnect"}
                </span>
                <ArrowRight className="h-4 w-4 transition-transform duration-300 group-hover:translate-x-1" />
              </button>
            </div>

            <p className="mt-10 font-serif text-[1rem] italic text-[#E7EFE3]/90">
              A place where you are heard. A place where you meet yourself.
            </p>
          </div>
        </section>
      </main>

      {/* 5. Minimal Footer (unchanged previous UI and text) */}
      <footer className="border-t border-[#303A34]/10 bg-[#F5F0E8] py-12 sm:py-14">
        <div className="mx-auto max-w-7xl px-6 sm:px-8 lg:px-12">
          <div className="flex flex-col justify-between gap-8 sm:flex-row sm:items-end">
            <div>
              <a
                href="#top"
                className="inline-flex items-center gap-2.5 text-[#303A34] focus:outline-none"
              >
                <BrandMark tone="dark" size="sm" />
                <span className="font-serif text-xl font-medium tracking-[-0.02em]">
                  Soul<span className="italic font-normal text-[#4E5A52]">Connect</span>
                </span>
              </a>
              <p className="mt-3 font-serif text-sm italic text-[#5B6860]">
                A place where you are heard. A place where you meet yourself.
              </p>
            </div>

            <nav
              aria-label="Footer navigation"
              className="flex flex-wrap items-center gap-x-7 gap-y-3 text-sm text-[#4E5A52]"
            >
              <a href="#about" className="transition-colors hover:text-[#303A34]">
                About
              </a>
              <a
                href="#how-it-works"
                className="transition-colors hover:text-[#303A34]"
              >
                How it works
              </a>
              <button
                type="button"
                onClick={onBeginConversation}
                className="text-left transition-colors hover:text-[#303A34]"
              >
                Begin your conversation
              </button>
            </nav>
          </div>

          <div className="mt-9 border-t border-[#303A34]/8 pt-6">
            <p className="max-w-2xl text-xs leading-relaxed text-[#66736B]">
              SoulConnect is an AI companion for reflection and emotional
              support, not a replacement for professional mental health care,
              diagnosis, or therapy.
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}
