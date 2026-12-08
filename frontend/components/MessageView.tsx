"use client";

import React, { useState } from "react";
import { ChatMessage, Citation, api } from "@/lib/api";
import { IconVolume } from "./Icons";

interface MessageViewProps {
  message: ChatMessage;
  onSpeak?: (text: string) => void;
}

function renderFormattedText(text: string): React.ReactNode {
  // Split fenced code blocks ```lang ... ```
  const parts = text.split(/(```[\s\S]*?```)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("```") && part.endsWith("```")) {
      const inner = part.slice(3, -3);
      const firstNewline = inner.indexOf("\n");
      const lang =
        firstNewline !== -1 ? inner.slice(0, firstNewline).trim() : "";
      const code =
        firstNewline !== -1 ? inner.slice(firstNewline + 1) : inner;
      return (
        <div
          key={idx}
          className="my-2.5 border border-obsidian-600 bg-obsidian-950 rounded"
        >
          {lang && (
            <div className="px-3 py-1 border-b border-obsidian-700 text-[11px] font-mono text-ink-muted uppercase tracking-wider">
              {lang}
            </div>
          )}
          <pre className="p-3 overflow-x-auto text-[12.5px] leading-relaxed font-mono text-ink-primary">
            <code>{code}</code>
          </pre>
        </div>
      );
    }

    const lines = part.split("\n");
    return (
      <div key={idx} className="space-y-1.5">
        {lines.map((line, lIdx) => {
          if (!line.trim()) {
            return <div key={lIdx} className="h-1" />;
          }
          // Inline bold **text** and inline code `code`
          const segments = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
          return (
            <p key={lIdx} className="leading-relaxed text-[13.5px]">
              {segments.map((seg, sIdx) => {
                if (seg.startsWith("**") && seg.endsWith("**")) {
                  return (
                    <strong key={sIdx} className="font-semibold text-ink-primary">
                      {seg.slice(2, -2)}
                    </strong>
                  );
                }
                if (seg.startsWith("`") && seg.endsWith("`")) {
                  return (
                    <code
                      key={sIdx}
                      className="px-1.5 py-0.5 bg-obsidian-950 border border-obsidian-700 rounded text-[12px] font-mono text-ink-primary"
                    >
                      {seg.slice(1, -1)}
                    </code>
                  );
                }
                return <React.Fragment key={sIdx}>{seg}</React.Fragment>;
              })}
            </p>
          );
        })}
      </div>
    );
  });
}

function CitationBlock({ citations }: { citations: Citation[] }) {
  const [expandedIdx, setExpandedIdx] = useState<number | null>(null);

  if (!citations || citations.length === 0) return null;

  // Deduplicate by document_id + page_number
  const unique: Citation[] = [];
  const seen = new Set<string>();
  for (const c of citations) {
    const key = `${c.document_id}:${c.page_number}`;
    if (!seen.has(key)) {
      seen.add(key);
      unique.push(c);
    }
  }

  return (
    <div className="mt-3 pt-2.5 border-t border-obsidian-700">
      <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted mb-1.5">
        Citations
      </div>
      <div className="flex flex-wrap gap-1.5">
        {unique.map((cite, idx) => (
          <button
            key={`${cite.document_id}-${cite.page_number}-${idx}`}
            type="button"
            onClick={() => setExpandedIdx(expandedIdx === idx ? null : idx)}
            className={`px-2 py-1 text-[11.5px] font-mono border rounded transition-colors ${
              expandedIdx === idx
                ? "bg-obsidian-700 border-ink-secondary text-ink-primary"
                : "bg-obsidian-900 border-obsidian-600 text-ink-secondary hover:border-ink-muted"
            }`}
          >
            {cite.filename} p.{cite.page_number}
          </button>
        ))}
      </div>
      {expandedIdx !== null && unique[expandedIdx] && (
        <div className="mt-2 p-2.5 bg-obsidian-950 border border-obsidian-700 rounded text-[12px] text-ink-secondary leading-relaxed">
          <div className="text-[11px] font-mono text-ink-muted mb-1">
            {unique[expandedIdx].filename} (page {unique[expandedIdx].page_number})
          </div>
          {unique[expandedIdx].excerpt}
        </div>
      )}
    </div>
  );
}

export function MessageView({ message, onSpeak }: MessageViewProps) {
  const isUser = message.role === "user";
  const [translation, setTranslation] = useState<{
    lang: string;
    text: string;
  } | null>(null);
  const [translating, setTranslating] = useState(false);

  async function handleTranslate(targetCode: "hi-IN" | "te-IN", label: string) {
    if (!message.content.trim()) return;
    if (translation?.lang === label) {
      setTranslation(null);
      return;
    }
    setTranslating(true);
    try {
      const res = await api.translateText(message.content.slice(0, 950), targetCode);
      setTranslation({
        lang: label,
        text: res.error ? `${res.translated_text} (${res.error})` : res.translated_text,
      });
    } finally {
      setTranslating(false);
    }
  }

  return (
    <div
      className={`border rounded-md px-4 py-3 ${
        isUser
          ? "bg-obsidian-800 border-obsidian-600 ml-8"
          : "bg-obsidian-900 border-obsidian-700 mr-4"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
            {isUser ? "You" : "Assistant"}
          </span>
          {!isUser && message.provider_used && message.provider_used !== "/" && (
            <span className="text-[11px] font-mono text-ink-muted">
              [{message.provider_used}]
            </span>
          )}
          {message.tool_calls && message.tool_calls.length > 0 && (
            <span className="text-[11px] font-mono text-ink-secondary">
              tools: {message.tool_calls.map((t) => t.tool).join(", ")}
            </span>
          )}
        </div>

        {!isUser && message.content.trim() && (
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={translating}
              onClick={() => handleTranslate("hi-IN", "HI")}
              className="px-1.5 py-0.5 text-[10.5px] font-mono border border-obsidian-700 rounded text-ink-muted hover:text-ink-primary hover:border-obsidian-600"
              title="Translate to Hindi via Sarvam"
            >
              HI
            </button>
            <button
              type="button"
              disabled={translating}
              onClick={() => handleTranslate("te-IN", "TE")}
              className="px-1.5 py-0.5 text-[10.5px] font-mono border border-obsidian-700 rounded text-ink-muted hover:text-ink-primary hover:border-obsidian-600"
              title="Translate to Telugu via Sarvam"
            >
              TE
            </button>
            {onSpeak && (
              <button
                type="button"
                onClick={() => onSpeak(message.content)}
                title="Read aloud"
                className="p-1 text-ink-muted hover:text-ink-primary border border-transparent hover:border-obsidian-600 rounded"
              >
                <IconVolume />
              </button>
            )}
          </div>
        )}
      </div>

      {message.attachments && message.attachments.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mb-2">
          {message.attachments.map((att, i) => (
            <span
              key={i}
              className="px-2 py-0.5 text-[11px] font-mono bg-obsidian-950 border border-obsidian-700 rounded text-ink-secondary"
            >
              attached: {att.name}
            </span>
          ))}
        </div>
      )}

      <div className="text-ink-primary break-words">
        {renderFormattedText(message.content)}
      </div>

      {translation && (
        <div className="mt-2.5 p-2.5 bg-obsidian-950 border border-obsidian-700 rounded text-[12.5px] text-ink-secondary">
          <div className="text-[10.5px] font-mono uppercase text-ink-muted mb-1">
            Translation ({translation.lang})
          </div>
          {translation.text}
        </div>
      )}

      {!isUser && message.citations && (
        <CitationBlock citations={message.citations} />
      )}
    </div>
  );
}
