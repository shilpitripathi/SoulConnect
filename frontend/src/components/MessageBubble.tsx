import { formatMessageTime } from "../lib/format";
import type { Message } from "../types/chat";

interface MessageBubbleProps {
  message: Message;
}

export function MessageBubble({ message }: MessageBubbleProps) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] sm:max-w-[75%]">
          <div className="rounded-2xl rounded-br-sm bg-[#EAE2D8] px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap text-[#2E2A26]">
            {message.content}
          </div>
          <p className="mt-1 pr-1 text-right text-[11px] text-[#8E8276]">
            {formatMessageTime(message.created_at)}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <span
        aria-hidden="true"
        className="mt-2 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#A8B9A0]/20 p-1"
      >
        <img
          src="/images/soulconnect-logo.png"
          alt=""
          width={20}
          height={20}
          className="h-full w-full object-contain select-none"
        />
      </span>
      <div className="max-w-[88%] sm:max-w-[78%]">
        <div className="rounded-2xl rounded-tl-sm border border-[#EAE2D8] bg-[#FFFDF9] px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap text-[#2E2A26] shadow-[0_1px_2px_rgba(46,42,38,0.03)]">
          {message.content}
        </div>
        <p className="mt-1 pl-1 text-[11px] text-[#8E8276]">
          SoulConnect · {formatMessageTime(message.created_at)}
        </p>
      </div>
    </div>
  );
}
