export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface Conversation {
  id: string;
  title: string;
  mode: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface Citation {
  document_id: string;
  filename: string;
  page_number: number;
  score: number;
  excerpt: string;
}

export interface ToolTrace {
  tool: string;
  ok: boolean;
  error?: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls?: ToolTrace[];
  citations?: Citation[];
  attachments?: { name: string }[];
  provider_used?: string | null;
  created_at: string;
}

export interface PendingAction {
  id: string;
  conversation_id: string;
  action_type: "send_email" | "add_calendar_event" | "delete_task";
  payload: Record<string, any>;
  summary: string;
  status: "pending" | "confirmed" | "cancelled" | "executed";
  result?: Record<string, any> | null;
  created_at: string;
}

export interface NoteDocument {
  id: string;
  filename: string;
  file_type: string;
  page_count: number;
  chunk_count: number;
  subject: string;
  warning?: string | null;
  created_at: string;
}

export interface TaskItem {
  id: string;
  title: string;
  subject: string;
  task_type: string;
  due_date: string | null;
  priority: "low" | "medium" | "high";
  estimated_minutes: number;
  status: "pending" | "in_progress" | "done";
  notes: string;
  created_at: string;
}

export interface UserProfile {
  id: string;
  name: string;
  branch: string;
  semester: number;
  subjects: string[];
  weak_topics: string[];
  preferred_language: "en" | "hi" | "te" | "hinglish";
  timetable: Record<string, string[]>;
  updated_at: string;
}

export interface AnalyticsSummary {
  quiz_attempts: Array<{
    id: string;
    subject: string;
    topic: string;
    total_questions: number;
    correct_answers: number;
    score_pct: number;
    created_at: string;
  }>;
  recent_activities: Array<{
    id: string;
    topic: string;
    subject: string;
    activity_type: string;
    duration_minutes: number;
    created_at: string;
  }>;
  average_quiz_score: number | null;
  total_study_minutes: number;
  task_counts: Record<string, number>;
}

export interface HealthStatus {
  status: string;
  providers: {
    groq: boolean;
    openrouter: boolean;
    sarvam: boolean;
    tavily: boolean;
  };
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetchJson<HealthStatus>("/api/health"),

  listConversations: () =>
    fetchJson<{ conversations: Conversation[] }>("/api/conversations"),

  createConversation: (title = "New Session", mode = "chat") =>
    fetchJson<{ conversation: Conversation }>(
      `/api/conversations?title=${encodeURIComponent(title)}&mode=${encodeURIComponent(mode)}`,
      { method: "POST" }
    ),

  getMessages: (conversationId: string) =>
    fetchJson<{ messages: ChatMessage[]; pending_actions: PendingAction[] }>(
      `/api/conversations/${conversationId}/messages`
    ),

  deleteConversation: (conversationId: string) =>
    fetchJson<{ deleted: boolean }>(`/api/conversations/${conversationId}`, {
      method: "DELETE",
    }),

  listNotes: () => fetchJson<{ documents: NoteDocument[] }>("/api/notes"),

  uploadNote: async (file: File, subject: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("subject", subject || "General");
    return fetchJson<{ document: NoteDocument }>("/api/notes/upload", {
      method: "POST",
      body: form,
    });
  },

  deleteNote: (id: string) =>
    fetchJson<{ deleted: boolean }>(`/api/notes/${id}`, { method: "DELETE" }),

  searchNotes: (q: string) =>
    fetchJson<{ chunks: Array<Citation & { content: string }> }>(
      `/api/notes/search?q=${encodeURIComponent(q)}&top_k=5`
    ),

  describeImage: async (file: File, prompt: string) => {
    const form = new FormData();
    form.append("image", file);
    form.append("prompt", prompt);
    return fetchJson<{ description: string; provider: string; model?: string }>(
      "/api/vision/describe",
      { method: "POST", body: form }
    );
  },

  transcribeAudio: async (blob: Blob, language: string) => {
    const form = new FormData();
    form.append("audio", blob, "recording.webm");
    form.append("language", language);
    return fetchJson<{
      transcript: string;
      language_code: string;
      provider: string;
      error?: string;
    }>("/api/voice/stt", { method: "POST", body: form });
  },

  synthesizeSpeech: (text: string, language: string) =>
    fetchJson<{
      audio_base64: string | null;
      mime_type: string | null;
      provider: string;
      language_code: string;
      text?: string;
    }>("/api/voice/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language }),
    }),

  translateText: (
    text: string,
    targetLanguageCode: "hi-IN" | "te-IN" | "en-IN",
    sourceLanguageCode = "en-IN"
  ) =>
    fetchJson<{
      translated_text: string;
      provider: string;
      error?: string;
    }>("/api/voice/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        source_language_code: sourceLanguageCode,
        target_language_code: targetLanguageCode,
      }),
    }),

  listTasks: () => fetchJson<{ tasks: TaskItem[] }>("/api/tasks"),

  createTask: (task: {
    title: string;
    subject: string;
    task_type: string;
    due_date?: string | null;
    priority: string;
    estimated_minutes: number;
  }) =>
    fetchJson<{ task: TaskItem }>("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(task),
    }),

  updateTaskStatus: (taskId: string, status: "pending" | "in_progress" | "done") =>
    fetchJson<{ task: TaskItem }>(`/api/tasks/${taskId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),

  buildSchedule: (days = 5, dailyStudyHours = 3.0) =>
    fetchJson<{
      schedule: Array<{
        day: string;
        classes: string[];
        study_blocks: Array<{
          title: string;
          subject: string;
          priority: string;
          minutes: number;
          due_date: string | null;
        }>;
        planned_minutes: number;
      }>;
    }>("/api/planner/schedule", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ days, daily_study_hours: dailyStudyHours }),
    }),

  resolveAction: (
    actionId: string,
    decision: "confirm" | "cancel",
    payloadOverride?: Record<string, any>
  ) =>
    fetchJson<{
      id: string;
      status: string;
      action_type: string;
      result?: Record<string, any>;
    }>(`/api/actions/${actionId}/resolve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        decision,
        payload_override: payloadOverride || null,
      }),
    }),

  getProfile: () => fetchJson<{ profile: UserProfile }>("/api/profile"),

  updateProfile: (updates: Partial<UserProfile>) =>
    fetchJson<{ profile: UserProfile }>("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updates),
    }),

  getAnalytics: () => fetchJson<AnalyticsSummary>("/api/analytics"),

  recordQuizScore: (payload: {
    subject: string;
    topic: string;
    total_questions: number;
    correct_answers: number;
  }) =>
    fetchJson<{ attempt: Record<string, any> }>("/api/analytics/quiz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};

export async function streamChat(
  payload: {
    conversation_id: string | null;
    message: string;
    mode: string;
    language: string;
    vision_context?: string | null;
    attachment_names?: string[];
  },
  handlers: {
    onMeta?: (data: { conversation_id: string }) => void;
    onToolStart?: (data: { tool: string }) => void;
    onToolResult?: (data: ToolTrace) => void;
    onCitations?: (data: Citation[]) => void;
    onConfirmationRequired?: (data: PendingAction) => void;
    onToken?: (text: string) => void;
    onDone?: (data: {
      full_text: string;
      provider: string;
      model: string;
      tool_calls: ToolTrace[];
      citations: Citation[];
    }) => void;
    onError?: (message: string) => void;
  }
) {
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!res.ok || !res.body) {
    const errText = await res.text();
    throw new Error(errText || `Stream failed: HTTP ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";

    for (const frame of frames) {
      const lines = frame.split("\n");
      let eventName = "message";
      let dataStr = "";
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataStr += line.slice(5).trim();
        }
      }
      if (!dataStr) continue;
      const parsed = JSON.parse(dataStr);

      if (eventName === "meta") handlers.onMeta?.(parsed);
      else if (eventName === "tool_start") handlers.onToolStart?.(parsed);
      else if (eventName === "tool_result") handlers.onToolResult?.(parsed);
      else if (eventName === "citations") handlers.onCitations?.(parsed);
      else if (eventName === "confirmation_required")
        handlers.onConfirmationRequired?.(parsed);
      else if (eventName === "token") handlers.onToken?.(parsed.text || "");
      else if (eventName === "done") handlers.onDone?.(parsed);
      else if (eventName === "error") handlers.onError?.(parsed.message || "Error");
    }
  }
}
