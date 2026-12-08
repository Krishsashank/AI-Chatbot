"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AnalyticsSummary,
  ChatMessage,
  Citation,
  Conversation,
  HealthStatus,
  NoteDocument,
  PendingAction,
  TaskItem,
  ToolTrace,
  UserProfile,
  api,
  streamChat,
} from "@/lib/api";
import {
  IconMic,
  IconPanelRight,
  IconPaperclip,
  IconPlus,
  IconStop,
  IconTrash,
} from "@/components/Icons";
import { MessageView } from "@/components/MessageView";
import { ConfirmationCard } from "@/components/ConfirmationCard";
import { InspectorPanel } from "@/components/InspectorPanel";

const MODES = [
  { id: "chat", label: "Chat" },
  { id: "notes", label: "Notes RAG" },
  { id: "planner", label: "Planner" },
  { id: "code", label: "Code & DSA" },
  { id: "placement", label: "Placement" },
  { id: "research", label: "Research" },
] as const;

const LANGUAGES = [
  { id: "en", label: "EN" },
  { id: "hi", label: "HI" },
  { id: "te", label: "TE" },
  { id: "hinglish", label: "Hinglish" },
] as const;

const STARTER_ACTIONS = [
  {
    mode: "notes",
    prompt: "List my uploaded notes and summarize the key concepts with page citations.",
  },
  {
    mode: "planner",
    prompt: "Check my deadlines and build a 4-day study schedule using my timetable.",
  },
  {
    mode: "placement",
    prompt: "Start a 1-question SDE technical mock interview or give today's DSA hint.",
  },
  {
    mode: "research",
    prompt: "Explain Transformer attention at intuitive, B.Tech exam, and research levels with reading links.",
  },
];

interface StagedAttachment {
  localId: string;
  file: File;
  kind: "image" | "doc";
  status: "indexing" | "ready" | "error";
  previewUrl?: string;
  doc?: NoteDocument;
  error?: string;
}

export default function WorkbenchPage() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pendingActions, setPendingActions] = useState<PendingAction[]>([]);

  const [mode, setMode] = useState<string>("chat");
  const [language, setLanguage] = useState<"en" | "hi" | "te" | "hinglish">("en");
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [activeTool, setActiveTool] = useState<string | null>(null);
  const [autoSpeak, setAutoSpeak] = useState(false);

  // Staged image & document attachments
  const [attachments, setAttachments] = useState<StagedAttachment[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Voice recording & sentence-level TTS queue
  const [recording, setRecording] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState<string | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const ttsQueueRef = useRef<string[]>([]);
  const ttsPlayingRef = useRef(false);

  // Right inspector state
  const [showInspector, setShowInspector] = useState(true);
  const [notes, setNotes] = useState<NoteDocument[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);

  const refreshSidebarData = useCallback(async () => {
    try {
      const [hRes, cRes, nRes, tRes, pRes, aRes] = await Promise.all([
        api.health(),
        api.listConversations(),
        api.listNotes(),
        api.listTasks(),
        api.getProfile(),
        api.getAnalytics(),
      ]);
      setHealth(hRes);
      setConversations(cRes.conversations);
      setNotes(nRes.documents);
      setTasks(tRes.tasks);
      setProfile(pRes.profile);
      setAnalytics(aRes);
      if (pRes.profile?.preferred_language) {
        setLanguage(pRes.profile.preferred_language);
      }
    } catch {
      // Backend may still be starting up
    }
  }, []);

  useEffect(() => {
    refreshSidebarData();
  }, [refreshSidebarData]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "auto" });
  }, [messages, pendingActions, streaming]);

  async function selectConversation(id: string) {
    setActiveConvId(id);
    const data = await api.getMessages(id);
    setMessages(data.messages);
    setPendingActions(data.pending_actions);
  }

  function startNewSession() {
    setActiveConvId(null);
    setMessages([]);
    setPendingActions([]);
    setAttachments([]);
  }

  async function speakText(text: string) {
    try {
      const tts = await api.synthesizeSpeech(text, language);
      if (tts.audio_base64 && tts.mime_type) {
        const audio = new Audio(`data:${tts.mime_type};base64,${tts.audio_base64}`);
        await new Promise<void>((resolve) => {
          audio.onended = () => resolve();
          audio.onerror = () => resolve();
          audio.play().catch(() => resolve());
        });
        return;
      }
    } catch {
      // Fall back to browser speech synthesis
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      await new Promise<void>((resolve) => {
        const utter = new SpeechSynthesisUtterance(text.slice(0, 600));
        utter.lang = language === "hi" ? "hi-IN" : language === "te" ? "te-IN" : "en-IN";
        utter.onend = () => resolve();
        utter.onerror = () => resolve();
        window.speechSynthesis.speak(utter);
      });
    }
  }

  async function drainTtsQueue() {
    if (ttsPlayingRef.current) return;
    ttsPlayingRef.current = true;
    try {
      while (ttsQueueRef.current.length > 0) {
        const next = ttsQueueRef.current.shift();
        if (next && next.trim()) {
          await speakText(next);
        }
      }
    } finally {
      ttsPlayingRef.current = false;
    }
  }

  function enqueueSentenceForTts(sentence: string) {
    ttsQueueRef.current.push(sentence);
    drainTtsQueue();
  }

  async function handleFilesPicked(picked: File[]) {
    for (const file of picked) {
      const localId = `${file.name}-${Date.now()}-${Math.random()}`;
      const isImage = file.type.startsWith("image/");

      if (isImage) {
        const previewUrl = URL.createObjectURL(file);
        setAttachments((prev) => [
          ...prev,
          { localId, file, kind: "image", status: "ready", previewUrl },
        ]);
      } else {
        setAttachments((prev) => [
          ...prev,
          { localId, file, kind: "doc", status: "indexing" },
        ]);
        try {
          const res = await api.uploadNote(file, "Chat Attachment");
          const doc = res.document;
          setAttachments((prev) =>
            prev.map((a) =>
              a.localId === localId
                ? {
                    ...a,
                    status: doc.chunk_count > 0 ? "ready" : "error",
                    doc,
                    error: doc.warning || undefined,
                  }
                : a
            )
          );
          api.listNotes().then((nRes) => setNotes(nRes.documents)).catch(() => {});
        } catch (err) {
          setAttachments((prev) =>
            prev.map((a) =>
              a.localId === localId
                ? {
                    ...a,
                    status: "error",
                    error: err instanceof Error ? err.message : "Upload failed",
                  }
                : a
            )
          );
        }
      }
    }
  }

  async function toggleRecording() {
    if (recording) {
      mediaRecorderRef.current?.stop();
      setRecording(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      audioChunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
        setVoiceStatus("Transcribing...");
        try {
          const res = await api.transcribeAudio(blob, language);
          if (res.transcript) {
            setInput((prev) => (prev ? `${prev} ${res.transcript}` : res.transcript));
            setVoiceStatus(`Transcribed (${res.provider})`);
          } else {
            setVoiceStatus(res.error || "No speech detected.");
          }
        } catch (err) {
          setVoiceStatus(err instanceof Error ? err.message : "STT error");
        }
        setTimeout(() => setVoiceStatus(null), 2600);
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
      setVoiceStatus("Recording... click stop when done");
    } catch {
      setVoiceStatus("Microphone permission denied or unavailable.");
      setTimeout(() => setVoiceStatus(null), 2600);
    }
  }

  async function handleSend(overrideText?: string, overrideMode?: string) {
    const text = (overrideText ?? input).trim();
    const stillIndexing = attachments.some((a) => a.status === "indexing");
    if (stillIndexing) return;
    if ((!text && attachments.length === 0) || streaming) return;

    const stagedToSend = [...attachments];
    setAttachments([]);

    const currentMode = overrideMode || mode;
    if (overrideMode) setMode(overrideMode);
    if (!overrideText) setInput("");

    const hasDocAttachment = stagedToSend.some((a) => a.kind === "doc");
    const promptText =
      text ||
      (hasDocAttachment
        ? "Read and summarize the attached document with page citations."
        : "Analyze the attached image and explain or solve it.");

    const tempUserId = `usr_${Date.now()}`;
    const tempAsstId = `asst_${Date.now()}`;
    const attachmentNames = stagedToSend.map((a) => a.file.name);

    setMessages((prev) => [
      ...prev,
      {
        id: tempUserId,
        conversation_id: activeConvId || "",
        role: "user",
        content: promptText,
        attachments: attachmentNames.map((name) => ({ name })),
        created_at: new Date().toISOString(),
      },
      {
        id: tempAsstId,
        conversation_id: activeConvId || "",
        role: "assistant",
        content: "",
        tool_calls: [],
        citations: [],
        created_at: new Date().toISOString(),
      },
    ]);

    setStreaming(true);
    const contextParts: string[] = [];

    for (const item of stagedToSend) {
      if (item.kind === "image") {
        setActiveTool(`vision: ${item.file.name}`);
        try {
          const vRes = await api.describeImage(item.file, promptText);
          contextParts.push(`[Image "${item.file.name}" analysis]:\n${vRes.description}`);
        } catch (err) {
          contextParts.push(
            `[Image "${item.file.name}" upload error: ${err instanceof Error ? err.message : "failed"}]`
          );
        }
      } else if (item.doc) {
        if (item.doc.chunk_count > 0) {
          contextParts.push(
            `[Student attached document "${item.doc.filename}" (document_id="${item.doc.id}", ${item.doc.page_count} pages, ${item.doc.chunk_count} chunks). Call summarize_unit or rag_search with document_id="${item.doc.id}" to read and cite it.]`
          );
        } else {
          contextParts.push(
            `[Student attached "${item.doc.filename}", but 0 text chunks could be extracted (${item.doc.warning || "empty/scanned PDF"}). Inform the student clearly.]`
          );
        }
      }
    }

    setActiveTool(null);
    const visionContext = contextParts.length > 0 ? contextParts.join("\n\n") : null;

    let resolvedConvId = activeConvId;
    let accumulated = "";
    let ttsSpokenUpTo = 0;
    const traceList: ToolTrace[] = [];
    let citeList: Citation[] = [];

    try {
      await streamChat(
        {
          conversation_id: activeConvId,
          message: promptText,
          mode: currentMode,
          language,
          vision_context: visionContext,
          attachment_names: attachmentNames,
        },
        {
          onMeta: (m) => {
            resolvedConvId = m.conversation_id;
            setActiveConvId(m.conversation_id);
          },
          onToolStart: (t) => setActiveTool(t.tool),
          onToolResult: (t) => {
            setActiveTool(null);
            traceList.push(t);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAsstId ? { ...m, tool_calls: [...traceList] } : m
              )
            );
          },
          onCitations: (cites) => {
            citeList = cites;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAsstId ? { ...m, citations: citeList } : m
              )
            );
          },
          onConfirmationRequired: (act) => {
            setPendingActions((prev) => [act, ...prev]);
          },
          onToken: (tok) => {
            accumulated += tok;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAsstId ? { ...m, content: accumulated } : m
              )
            );
            if (autoSpeak) {
              const unsent = accumulated.slice(ttsSpokenUpTo);
              const match = unsent.match(/^([\s\S]*?[.!?।]\s)/);
              if (match) {
                ttsSpokenUpTo += match[1].length;
                enqueueSentenceForTts(match[1]);
              }
            }
          },
          onDone: (d) => {
            const finalText = d.full_text || accumulated;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAsstId
                  ? {
                      ...m,
                      content: finalText,
                      provider_used: `${d.provider}/${d.model}`,
                      tool_calls: d.tool_calls || traceList,
                      citations: d.citations || citeList,
                    }
                  : m
              )
            );
            if (autoSpeak && finalText.slice(ttsSpokenUpTo).trim()) {
              enqueueSentenceForTts(finalText.slice(ttsSpokenUpTo));
            }
          },
          onError: (msg) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAsstId ? { ...m, content: `Error: ${msg}` } : m
              )
            );
          },
        }
      );
      if (resolvedConvId) {
        const [listRes, tRes] = await Promise.all([
          api.listConversations(),
          api.listTasks(),
        ]);
        setConversations(listRes.conversations);
        setTasks(tRes.tasks);
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === tempAsstId
            ? {
                ...m,
                content: `Request failed: ${
                  err instanceof Error ? err.message : "Backend unreachable"
                }`,
              }
            : m
        )
      );
    } finally {
      setStreaming(false);
      setActiveTool(null);
    }
  }

  function handleQuickNoteAction(
    doc: NoteDocument,
    action: "summarize" | "mcq" | "flashcards" | "exam"
  ) {
    const prompts = {
      summarize: `Use summarize_unit on document_id "${doc.id}" (${doc.filename}) and write a clear unit summary with page citations.`,
      mcq: `Use generate_quiz (mode="mcq", count=5, document_id="${doc.id}") to create 5 grounded MCQs from "${doc.filename}" with an answer key.`,
      flashcards: `Use generate_quiz (mode="flashcards", count=6, document_id="${doc.id}") to create 6 revision flashcards from "${doc.filename}".`,
      exam: `Use generate_quiz (mode="exam_answer", document_id="${doc.id}") to write a structured B.Tech 10-mark exam answer from "${doc.filename}" with citations.`,
    };
    handleSend(prompts[action], "notes");
  }

  const openTaskCount = tasks.filter((t) => t.status !== "done").length;

  return (
    <div className="h-screen w-screen bg-obsidian-950 text-ink-primary flex flex-col overflow-hidden">
      {/* Top Utility Bar */}
      <header className="h-11 shrink-0 border-b border-obsidian-700 bg-obsidian-900 px-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-4 min-w-0">
          <span className="text-[12px] font-mono font-semibold tracking-widest uppercase text-ink-primary whitespace-nowrap">
            Study Workbench
          </span>

          <nav className="hidden md:flex items-center gap-1">
            {MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                className={`px-2.5 py-1 text-[12px] rounded transition-colors ${
                  mode === m.id
                    ? "bg-obsidian-700 text-ink-primary border border-obsidian-600"
                    : "text-ink-muted hover:text-ink-secondary border border-transparent"
                }`}
              >
                {m.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2.5">
          <div className="flex items-center border border-obsidian-700 bg-obsidian-950 rounded p-0.5 text-[11px] font-mono">
            {LANGUAGES.map((l) => (
              <button
                key={l.id}
                type="button"
                onClick={async () => {
                  setLanguage(l.id);
                  try {
                    await api.updateProfile({ preferred_language: l.id });
                  } catch {
                    // ignore
                  }
                }}
                className={`px-2 py-0.5 rounded transition-colors ${
                  language === l.id
                    ? "bg-obsidian-700 text-ink-primary"
                    : "text-ink-muted hover:text-ink-secondary"
                }`}
              >
                {l.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setAutoSpeak((v) => !v)}
            className={`px-2 py-1 text-[11px] font-mono border rounded ${
              autoSpeak
                ? "border-ink-secondary bg-obsidian-700 text-ink-primary"
                : "border-obsidian-700 text-ink-muted hover:text-ink-secondary"
            }`}
          >
            Voice Out: {autoSpeak ? "ON" : "OFF"}
          </button>

          <div
            className="hidden sm:flex items-center gap-1.5 px-2 py-1 border border-obsidian-700 bg-obsidian-950 rounded text-[11px] font-mono text-ink-muted"
            title="Configured providers"
          >
            <span
              className={`w-1.5 h-1.5 rounded-sm ${
                health?.providers.groq || health?.providers.openrouter
                  ? "bg-emerald-500"
                  : "bg-amber-500"
              }`}
            />
            <span>
              {health?.providers.groq
                ? "Groq"
                : health?.providers.openrouter
                ? "OpenRouter"
                : "Local"}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setShowInspector((s) => !s)}
            className="p-1.5 border border-obsidian-700 rounded text-ink-secondary hover:text-ink-primary hover:border-obsidian-600"
            title="Toggle Inspector"
          >
            <IconPanelRight />
          </button>
        </div>
      </header>

      {/* Main 3-Pane Body */}
      <div className="flex-1 flex min-h-0">
        {/* Left Conversation Rail */}
        <aside className="hidden lg:flex w-60 shrink-0 border-r border-obsidian-700 bg-obsidian-900 flex-col">
          <div className="p-2.5 border-b border-obsidian-700">
            <button
              type="button"
              onClick={startNewSession}
              className="w-full flex items-center justify-center gap-1.5 py-1.5 px-3 bg-ink-primary text-obsidian-950 text-[12.5px] font-medium rounded hover:opacity-90"
            >
              <IconPlus />
              <span>New Session</span>
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            <div className="px-2 py-1 text-[10.5px] font-mono uppercase tracking-wider text-ink-muted">
              Sessions
            </div>
            {conversations.length === 0 ? (
              <div className="px-2 py-3 text-[12px] text-ink-muted">
                No saved sessions yet.
              </div>
            ) : (
              conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`group flex items-center justify-between gap-1 px-2.5 py-2 rounded text-[12.5px] cursor-pointer border ${
                    activeConvId === conv.id
                      ? "bg-obsidian-800 border-obsidian-600 text-ink-primary"
                      : "border-transparent text-ink-secondary hover:bg-obsidian-850"
                  }`}
                  onClick={() => selectConversation(conv.id)}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate">{conv.title || "Untitled"}</div>
                    <div className="text-[10.5px] font-mono text-ink-muted">
                      {conv.mode}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={async (e) => {
                      e.stopPropagation();
                      await api.deleteConversation(conv.id);
                      if (activeConvId === conv.id) startNewSession();
                      refreshSidebarData();
                    }}
                    className="opacity-0 group-hover:opacity-100 p-1 text-ink-muted hover:text-red-400"
                    title="Delete session"
                  >
                    <IconTrash />
                  </button>
                </div>
              ))
            )}
          </div>

          {profile && (
            <div className="p-3 border-t border-obsidian-700 bg-obsidian-950 text-[11.5px]">
              <div className="text-ink-primary font-medium truncate">
                {profile.branch}
              </div>
              <div className="font-mono text-ink-muted">
                Sem {profile.semester} / {notes.length} docs / {openTaskCount} open tasks
              </div>
            </div>
          )}
        </aside>

        {/* Center Chat & Multimodal Pane */}
        <main className="flex-1 flex flex-col min-w-0 bg-obsidian-950">
          {/* Mobile mode bar */}
          <div className="flex md:hidden items-center gap-1 px-3 py-1.5 border-b border-obsidian-700 bg-obsidian-900 overflow-x-auto">
            {MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                className={`px-2 py-1 text-[11.5px] whitespace-nowrap rounded ${
                  mode === m.id
                    ? "bg-obsidian-700 text-ink-primary"
                    : "text-ink-muted"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {mode === "notes" && (
            <div className="px-4 py-1.5 border-b border-obsidian-700 bg-obsidian-900 flex items-center justify-between gap-2 text-[11.5px] font-mono">
              <span className="text-ink-secondary">
                Notes RAG Mode: Answering strictly from your {notes.length} indexed file(s).
              </span>
              <button
                type="button"
                onClick={() => setMode("chat")}
                className="text-ink-primary underline hover:opacity-80"
              >
                Switch to General Chat
              </button>
            </div>
          )}

          {/* Message Feed */}
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-3">
            {messages.length === 0 ? (
              <div className="max-w-2xl mx-auto mt-10 border border-obsidian-700 bg-obsidian-900 rounded-md p-5 space-y-4">
                <div>
                  <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                    B.Tech Study & Agentic Workspace
                  </div>
                  <h1 className="text-[16px] font-semibold text-ink-primary mt-1">
                    Ready for notes Q&A, study scheduling, code debugging, or voice practice.
                  </h1>
                  <p className="text-[12.5px] text-ink-secondary mt-1">
                    Attach PDF, PPTX, DOCX, or image files below, or use the mic to speak in English, Hindi, Telugu, or Hinglish.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {STARTER_ACTIONS.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => handleSend(item.prompt, item.mode)}
                      className="text-left p-3 border border-obsidian-700 bg-obsidian-950 rounded hover:border-obsidian-600 transition-colors"
                    >
                      <div className="text-[10.5px] font-mono uppercase text-ink-muted mb-1">
                        {item.mode}
                      </div>
                      <div className="text-[12.5px] text-ink-primary leading-snug">
                        {item.prompt}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="max-w-3xl mx-auto space-y-3">
                {messages.map((msg) => (
                  <MessageView
                    key={msg.id}
                    message={msg}
                    onSpeak={speakText}
                  />
                ))}

                {pendingActions.map((act) => (
                  <ConfirmationCard
                    key={act.id}
                    action={act}
                    onResolved={(updated) => {
                      setPendingActions((prev) =>
                        prev.map((a) => (a.id === updated.id ? updated : a))
                      );
                      refreshSidebarData();
                    }}
                  />
                ))}

                {streaming && (
                  <div className="text-[11.5px] font-mono text-ink-muted px-1">
                    {activeTool
                      ? `Executing: ${activeTool}...`
                      : "Streaming response..."}
                  </div>
                )}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Composer Bar */}
          <div className="border-t border-obsidian-700 bg-obsidian-900 p-3">
            <div className="max-w-3xl mx-auto space-y-2">
              {(attachments.length > 0 || voiceStatus) && (
                <div className="flex flex-wrap items-center gap-2 text-[11.5px] font-mono">
                  {attachments.map((item) => (
                    <div
                      key={item.localId}
                      className={`flex items-center gap-2 px-2.5 py-1 bg-obsidian-950 border rounded ${
                        item.status === "error"
                          ? "border-amber-600 text-amber-300"
                          : "border-obsidian-600 text-ink-primary"
                      }`}
                    >
                      {item.previewUrl && (
                        <img
                          src={item.previewUrl}
                          alt={item.file.name}
                          className="w-5 h-5 object-cover rounded border border-obsidian-700"
                        />
                      )}
                      <span>
                        {item.kind === "image"
                          ? `Image: ${item.file.name}`
                          : item.status === "indexing"
                          ? `Indexing ${item.file.name}...`
                          : item.status === "error"
                          ? `${item.file.name}: ${item.error}`
                          : `Ready: ${item.file.name} (${item.doc?.page_count}p, ${item.doc?.chunk_count} chunks)`}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setAttachments((prev) =>
                            prev.filter((a) => a.localId !== item.localId)
                          )
                        }
                        className="text-ink-muted hover:text-ink-primary"
                      >
                        x
                      </button>
                    </div>
                  ))}
                  {voiceStatus && (
                    <div className="px-2.5 py-1 bg-obsidian-950 border border-obsidian-700 rounded text-ink-secondary">
                      {voiceStatus}
                    </div>
                  )}
                </div>
              )}

              <div className="flex items-end gap-2 bg-obsidian-950 border border-obsidian-600 rounded-md p-2 focus-within:border-ink-secondary">
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept="image/*,.pdf,.pptx,.ppt,.docx,.doc,.txt,.md,.csv,.py,.c,.cpp,.java"
                  className="hidden"
                  onChange={(e) => {
                    const picked = Array.from(e.target.files || []);
                    if (picked.length > 0) handleFilesPicked(picked);
                    e.target.value = "";
                  }}
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  title="Attach PDF, PPTX, DOCX, TXT, code, or image"
                  className="p-2 text-ink-secondary hover:text-ink-primary border border-obsidian-700 rounded hover:border-obsidian-600"
                >
                  <IconPaperclip />
                </button>

                <button
                  type="button"
                  onClick={toggleRecording}
                  title={recording ? "Stop recording" : "Voice input"}
                  className={`p-2 border rounded transition-colors ${
                    recording
                      ? "bg-red-950 border-red-600 text-red-300"
                      : "border-obsidian-700 text-ink-secondary hover:text-ink-primary hover:border-obsidian-600"
                  }`}
                >
                  {recording ? <IconStop /> : <IconMic />}
                </button>

                <textarea
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder={`Ask in ${language.toUpperCase()} (${mode} mode)...`}
                  className="flex-1 bg-transparent resize-none text-[13.5px] text-ink-primary placeholder:text-ink-muted focus:outline-none py-1.5 max-h-36"
                />

                <button
                  type="button"
                  disabled={
                    streaming ||
                    attachments.some((a) => a.status === "indexing") ||
                    (!input.trim() && attachments.length === 0)
                  }
                  onClick={() => handleSend()}
                  className="px-3.5 py-1.5 bg-ink-primary text-obsidian-950 text-[12.5px] font-medium rounded hover:opacity-90 disabled:opacity-40"
                >
                  Send
                </button>
              </div>
            </div>
          </div>
        </main>

        {/* Right Context Inspector */}
        {showInspector && (
          <InspectorPanel
            notes={notes}
            tasks={tasks}
            profile={profile}
            analytics={analytics}
            onRefreshNotes={refreshSidebarData}
            onRefreshTasks={refreshSidebarData}
            onRefreshProfile={refreshSidebarData}
            onQuickNoteAction={handleQuickNoteAction}
          />
        )}
      </div>
    </div>
  );
}
