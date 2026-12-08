"use client";

import React, { useState } from "react";
import { API_BASE, PendingAction, api } from "@/lib/api";

interface ConfirmationCardProps {
  action: PendingAction;
  onResolved: (updated: PendingAction) => void;
}

export function ConfirmationCard({ action, onResolved }: ConfirmationCardProps) {
  const [busy, setBusy] = useState(false);
  const [toEmail, setToEmail] = useState(String(action.payload.to_email || ""));
  const [emailSubject, setEmailSubject] = useState(
    String(action.payload.subject || "")
  );
  const [emailBody, setEmailBody] = useState(String(action.payload.body || ""));

  async function handleDecision(decision: "confirm" | "cancel") {
    setBusy(true);
    try {
      const override =
        decision === "confirm" && action.action_type === "send_email"
          ? { to_email: toEmail, subject: emailSubject, body: emailBody }
          : undefined;
      const res = await api.resolveAction(action.id, decision, override);
      onResolved({
        ...action,
        payload: override ? { ...action.payload, ...override } : action.payload,
        status: res.status as PendingAction["status"],
        result: res.result || null,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border border-amber-700/60 bg-obsidian-900 rounded-md p-3.5 mr-4">
      <div className="flex items-center justify-between gap-2 mb-2">
        <span className="text-[11px] font-mono uppercase tracking-wider text-amber-400">
          Confirmation Required / {action.action_type}
        </span>
        <span className="text-[11px] font-mono text-ink-muted uppercase">
          {action.status}
        </span>
      </div>

      <p className="text-[13px] text-ink-primary mb-2">{action.summary}</p>

      {action.action_type === "send_email" && (
        <div className="bg-obsidian-950 border border-obsidian-700 rounded p-2.5 text-[12px] space-y-2 mb-3">
          {action.status === "pending" ? (
            <>
              <div className="flex items-center gap-2">
                <span className="font-mono text-ink-muted w-14">To:</span>
                <input
                  type="text"
                  value={toEmail}
                  onChange={(e) => setToEmail(e.target.value)}
                  className="flex-1 px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded font-mono text-ink-primary"
                />
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-ink-muted w-14">Subj:</span>
                <input
                  type="text"
                  value={emailSubject}
                  onChange={(e) => setEmailSubject(e.target.value)}
                  className="flex-1 px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded font-mono text-ink-primary"
                />
              </div>
              <textarea
                rows={4}
                value={emailBody}
                onChange={(e) => setEmailBody(e.target.value)}
                className="w-full px-2 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary leading-relaxed"
              />
            </>
          ) : (
            <div className="font-mono text-ink-secondary space-y-1">
              <div>To: {action.payload.to_email}</div>
              <div>Subject: {action.payload.subject}</div>
              <div className="pt-1 border-t border-obsidian-800 whitespace-pre-wrap font-sans text-ink-primary">
                {action.payload.body}
              </div>
            </div>
          )}
        </div>
      )}

      {action.action_type === "add_calendar_event" && (
        <div className="bg-obsidian-950 border border-obsidian-700 rounded p-2.5 text-[12px] font-mono text-ink-secondary space-y-1 mb-3">
          <div>Title: {action.payload.title}</div>
          <div>When: {action.payload.start_iso}</div>
          <div>Duration: {action.payload.duration_minutes} min</div>
        </div>
      )}

      {action.status === "pending" && (
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => handleDecision("confirm")}
            className="px-3 py-1.5 text-[12px] font-medium bg-ink-primary text-obsidian-950 rounded hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Working..." : "Confirm & Execute"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => handleDecision("cancel")}
            className="px-3 py-1.5 text-[12px] border border-obsidian-600 text-ink-secondary rounded hover:text-ink-primary hover:border-ink-muted disabled:opacity-50"
          >
            Cancel
          </button>
        </div>
      )}

      {action.status === "executed" && action.result && (
        <div className="flex flex-wrap gap-2 mt-2 text-[12px]">
          {action.result.ics_download_url && (
            <a
              href={`${API_BASE}${action.result.ics_download_url}`}
              className="px-2.5 py-1 border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
            >
              Download .ics
            </a>
          )}
          {action.result.google_calendar_url && (
            <a
              href={action.result.google_calendar_url}
              target="_blank"
              rel="noreferrer"
              className="px-2.5 py-1 border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
            >
              Open in Google Calendar
            </a>
          )}
          {action.result.mailto_url && (
            <a
              href={action.result.mailto_url}
              className="px-2.5 py-1 border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
            >
              Open in Mail Client
            </a>
          )}
        </div>
      )}
    </div>
  );
}
