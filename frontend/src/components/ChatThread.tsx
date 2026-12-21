import { Fragment, type ReactNode, useLayoutEffect, useRef, useState } from "react";

import { formatMoney } from "@/lib/format";
import type { EmailDetail, ReplyRead } from "@/lib/types";

import { formatTime } from "./EmailList";

interface ChatThreadProps {
  email: EmailDetail;
  /** The reply as it is in the textarea, or null when there is no draft to review. */
  draft: string | null;
}

interface Message {
  key: string;
  time: string | null;
  bubble: ReactNode;
}

type Side = "carrier" | "us" | "draft";

const BUBBLE_STYLES: Record<Side, string> = {
  carrier: "rounded-bl-md bg-slate-100 text-slate-800",
  us: "rounded-br-md bg-linear-to-r from-[#4F46E5] to-[#9333EA] text-white",
  draft: "rounded-br-md border border-dashed border-indigo-400 bg-indigo-50 text-slate-800",
};

function formatClock(value: string): string {
  return new Date(value).toLocaleTimeString(undefined, { timeStyle: "short" });
}

function formatDay(value: string): string {
  return new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" });
}

/** The price our reply states, or null if the broker wrote something else. */
function priceOfReply(email: EmailDetail, text: string): string | null {
  const price =
    email.decision === "counter"
      ? email.counter_rate
      : email.decision === "accept"
        ? email.offered_rate
        : null;
  const amounts = text.match(/\d[\d,]*(\.\d+)?/g) ?? [];
  const stated = amounts.some((amount) => Number(amount.replaceAll(",", "")) === Number(price));
  return price !== null && stated ? price : null;
}

interface BubbleProps {
  side: Side;
  text: string;
  time?: string | null;
  price: string | null;
  /** The email that is being reviewed. */
  current?: boolean;
  children?: ReactNode;
}

function Bubble({ side, text, time, price, current = false, children }: BubbleProps) {
  return (
    <div className={`flex flex-col ${side === "carrier" ? "items-start" : "items-end"}`}>
      <p
        className={`max-w-[75%] whitespace-pre-wrap wrap-anywhere rounded-2xl px-4 py-2.5 text-sm ${
          BUBBLE_STYLES[side]
        } ${current ? "ring-1 ring-indigo-400" : ""}`}
      >
        <span className="sr-only">{side === "carrier" ? "Carrier: " : "Us: "}</span>
        {text}
      </p>
      <div
        className={`mt-1 flex max-w-[75%] flex-wrap items-center gap-x-2 gap-y-1 px-1 text-xs text-slate-500 ${
          side === "carrier" ? "" : "justify-end text-right"
        }`}
      >
        {time && <span>{formatClock(time)}</span>}
        {price !== null && (
          <span className="rounded-full bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-700">
            {formatMoney(price).replace(/\.00$/, "")}
          </span>
        )}
        {children}
      </div>
    </div>
  );
}

function CurrentEmail({ email }: { email: EmailDetail }) {
  const [showFull, setShowFull] = useState(false);
  // An email that only quotes earlier messages has no new text.
  const shortText = email.new_text || email.body;
  const hasQuotes = shortText !== email.body.trim() && shortText !== email.body;

  return (
    <Bubble
      side="carrier"
      text={showFull ? email.body : shortText}
      time={email.received_at}
      price={email.offered_rate}
      current
    >
      {hasQuotes && (
        <button
          type="button"
          aria-expanded={showFull}
          onClick={() => setShowFull(!showFull)}
          className="font-semibold text-indigo-600 hover:underline"
        >
          {showFull ? "Hide full email" : "Show full email"}
        </button>
      )}
    </Bubble>
  );
}

/** What happened to the reply. The email keeps refreshing, so this updates by itself. */
function ReplyStatusLine({ reply }: { reply: ReplyRead | null }) {
  if (reply === null) return <span>Approved, not emailed</span>;
  if (reply.status === "failed") {
    return (
      <span className="wrap-anywhere text-red-700">
        <span className="font-semibold">Reply to {reply.to_email} failed:</span> {reply.error}
      </span>
    );
  }
  if (reply.status === "sent") {
    return (
      <span className="wrap-anywhere text-emerald-700">
        Sent to {reply.to_email}
        {reply.sent_at && ` at ${formatTime(reply.sent_at)}`}
      </span>
    );
  }
  return <span>{reply.status === "queued" ? "Waiting to send..." : "Sending..."}</span>;
}

function messagesOf(email: EmailDetail, draft: string | null): Message[] {
  const messages: Message[] = email.conversation.map((message, index) => ({
    key: `earlier-${index}`,
    time: message.time,
    bubble: (
      <Bubble
        side={message.who}
        text={message.text}
        time={message.time}
        price={message.price}
      />
    ),
  }));
  messages.push({
    key: "current",
    time: email.received_at,
    bubble: <CurrentEmail email={email} />,
  });
  // An earlier email can be answered after the current one arrived.
  messages.sort((a, b) => Date.parse(a.time ?? "") - Date.parse(b.time ?? ""));

  const replied = email.status === "approved" || email.status === "auto_replied";
  if (replied && email.draft_reply !== null) {
    const { reply, draft_reply: text } = email;
    messages.push({
      key: "reply",
      time: reply?.sent_at ?? email.reviewed_at,
      bubble: (
        // Once the reply is sent, its status already says when.
        <Bubble
          side="us"
          text={text}
          time={reply?.sent_at ? null : email.reviewed_at}
          price={priceOfReply(email, text)}
        >
          <ReplyStatusLine reply={reply} />
        </Bubble>
      ),
    });
  }
  if (draft !== null && draft.trim() !== "") {
    messages.push({
      key: "draft",
      time: null,
      bubble: (
        <Bubble side="draft" text={draft} price={priceOfReply(email, draft)}>
          <span className="font-semibold text-indigo-600">Draft, not sent</span>
        </Bubble>
      ),
    });
  }
  return messages;
}

/** The messages with this carrier about this load, like in a messages app, oldest first. */
export function ChatThread({ email, draft }: ChatThreadProps) {
  const listRef = useRef<HTMLOListElement>(null);

  // Only when the email is opened: a refresh must not move what the broker is reading.
  useLayoutEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, []);

  const messages = messagesOf(email, draft);
  const days = messages.map(({ time }) => (time === null ? null : formatDay(time)));

  return (
    <ol
      ref={listRef}
      tabIndex={0}
      aria-label="Conversation"
      className="max-h-[32rem] space-y-4 overflow-y-auto p-6"
    >
      {messages.map(({ key, bubble }, index) => (
        <Fragment key={key}>
          {days[index] !== null && days[index] !== days[index - 1] && (
            <li className="text-center text-xs font-medium text-slate-400">{days[index]}</li>
          )}
          <li>{bubble}</li>
        </Fragment>
      ))}
    </ol>
  );
}
