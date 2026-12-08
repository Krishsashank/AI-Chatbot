"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AnalyticsSummary,
  NoteDocument,
  TaskItem,
  UserProfile,
  api,
} from "@/lib/api";
import { IconTrash } from "./Icons";

interface InspectorPanelProps {
  notes: NoteDocument[];
  tasks: TaskItem[];
  profile: UserProfile | null;
  analytics: AnalyticsSummary | null;
  onRefreshNotes: () => void;
  onRefreshTasks: () => void;
  onRefreshProfile: () => void;
  onQuickNoteAction: (
    doc: NoteDocument,
    action: "summarize" | "mcq" | "flashcards" | "exam"
  ) => void;
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;

export function InspectorPanel({
  notes,
  tasks,
  profile,
  analytics,
  onRefreshNotes,
  onRefreshTasks,
  onRefreshProfile,
  onQuickNoteAction,
}: InspectorPanelProps) {
  const [tab, setTab] = useState<"notes" | "planner" | "profile">("notes");
  const [subjectTag, setSubjectTag] = useState("General");
  const [uploading, setUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<string | null>(null);
  const [noteQuery, setNoteQuery] = useState("");
  const [noteHits, setNoteHits] = useState<
    Array<{ filename: string; page_number: number; excerpt: string }>
  >([]);
  const fileRef = useRef<HTMLInputElement | null>(null);

  // Task creation state
  const [taskTitle, setTaskTitle] = useState("");
  const [taskSubject, setTaskSubject] = useState("General");
  const [taskType, setTaskType] = useState("study");
  const [taskDue, setTaskDue] = useState("");
  const [taskPriority, setTaskPriority] = useState("medium");
  const [schedulePreview, setSchedulePreview] = useState<
    Array<{
      day: string;
      classes: string[];
      study_blocks: Array<{ title: string; subject: string; minutes: number }>;
    }>
  >([]);

  // Profile & timetable state (synced via useEffect when profile loads)
  const [nameInput, setNameInput] = useState("Student");
  const [branchInput, setBranchInput] = useState("");
  const [semesterInput, setSemesterInput] = useState("5");
  const [subjectsInput, setSubjectsInput] = useState("");
  const [weakInput, setWeakInput] = useState("");
  const [timetableInput, setTimetableInput] = useState<Record<string, string>>({});
  const [profileSaved, setProfileSaved] = useState(false);

  // Quick quiz logger state
  const [quizSubject, setQuizSubject] = useState("DSA");
  const [quizTopic, setQuizTopic] = useState("");
  const [quizTotal, setQuizTotal] = useState("5");
  const [quizCorrect, setQuizCorrect] = useState("4");

  useEffect(() => {
    if (!profile) return;
    setNameInput(profile.name || "Student");
    setBranchInput(profile.branch || "");
    setSemesterInput(String(profile.semester || 5));
    setSubjectsInput((profile.subjects || []).join(", "));
    setWeakInput((profile.weak_topics || []).join(", "));
    const tt: Record<string, string> = {};
    for (const day of WEEKDAYS) {
      tt[day] = (profile.timetable?.[day] || []).join(", ");
    }
    setTimetableInput(tt);
  }, [profile]);

  async function handleNoteUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setUploadStatus(null);
    try {
      const res = await api.uploadNote(file, subjectTag);
      if (res.document.warning) {
        setUploadStatus(res.document.warning);
      } else {
        setUploadStatus(
          `Indexed ${res.document.filename} (${res.document.page_count}p, ${res.document.chunk_count} chunks)`
        );
      }
      onRefreshNotes();
    } catch (err) {
      setUploadStatus(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleSearchNotes(e: React.FormEvent) {
    e.preventDefault();
    if (!noteQuery.trim()) {
      setNoteHits([]);
      return;
    }
    const res = await api.searchNotes(noteQuery.trim());
    setNoteHits(res.chunks);
  }

  async function handleAddTask(e: React.FormEvent) {
    e.preventDefault();
    if (!taskTitle.trim()) return;
    await api.createTask({
      title: taskTitle.trim(),
      subject: taskSubject.trim() || "General",
      task_type: taskType,
      due_date: taskDue || null,
      priority: taskPriority,
      estimated_minutes: 60,
    });
    setTaskTitle("");
    setTaskDue("");
    onRefreshTasks();
  }

  async function handleBuildSchedule() {
    const res = await api.buildSchedule(4, 3.0);
    setSchedulePreview(res.schedule);
  }

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    const parsedTimetable: Record<string, string[]> = {};
    for (const day of WEEKDAYS) {
      const slots = (timetableInput[day] || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      if (slots.length > 0) parsedTimetable[day] = slots;
    }

    await api.updateProfile({
      name: nameInput.trim() || "Student",
      branch: branchInput || profile?.branch,
      semester: Number(semesterInput) || profile?.semester || 5,
      subjects: subjectsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      weak_topics: weakInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      timetable: parsedTimetable,
    });
    setProfileSaved(true);
    setTimeout(() => setProfileSaved(false), 1800);
    onRefreshProfile();
  }

  async function handleLogQuiz(e: React.FormEvent) {
    e.preventDefault();
    if (!quizTopic.trim()) return;
    await api.recordQuizScore({
      subject: quizSubject.trim() || "General",
      topic: quizTopic.trim(),
      total_questions: Math.max(1, Number(quizTotal) || 5),
      correct_answers: Math.max(0, Number(quizCorrect) || 0),
    });
    setQuizTopic("");
    onRefreshProfile();
  }

  return (
    <aside className="w-80 shrink-0 border-l border-obsidian-700 bg-obsidian-900 flex flex-col h-full">
      <div className="flex border-b border-obsidian-700 text-[12px]">
        {(["notes", "planner", "profile"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`flex-1 py-2.5 font-mono uppercase tracking-wider border-b-2 transition-colors ${
              tab === t
                ? "border-ink-primary text-ink-primary bg-obsidian-850"
                : "border-transparent text-ink-muted hover:text-ink-secondary"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-4 text-[12.5px]">
        {tab === "notes" && (
          <>
            <div className="border border-obsidian-700 bg-obsidian-950 rounded p-3 space-y-2">
              <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                Ingest Syllabus / Notes (PDF, PPTX, DOCX, TXT)
              </div>
              <input
                type="text"
                value={subjectTag}
                onChange={(e) => setSubjectTag(e.target.value)}
                placeholder="Subject (e.g. Operating Systems)"
                className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary placeholder:text-ink-muted focus:outline-none focus:border-ink-secondary"
              />
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.pptx,.ppt,.docx,.doc,.txt,.md,.csv"
                onChange={handleNoteUpload}
                className="hidden"
              />
              <button
                type="button"
                disabled={uploading}
                onClick={() => fileRef.current?.click()}
                className="w-full py-1.5 bg-ink-primary text-obsidian-950 font-medium rounded hover:opacity-90 disabled:opacity-50"
              >
                {uploading ? "Indexing chunks..." : "Upload Document"}
              </button>
              {uploadStatus && (
                <div className="p-2 bg-obsidian-900 border border-obsidian-700 rounded text-[11.5px] text-ink-secondary">
                  {uploadStatus}
                </div>
              )}
            </div>

            <form onSubmit={handleSearchNotes} className="space-y-1.5">
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={noteQuery}
                  onChange={(e) => setNoteQuery(e.target.value)}
                  placeholder="Quick search notes..."
                  className="flex-1 px-2.5 py-1.5 bg-obsidian-950 border border-obsidian-700 rounded text-ink-primary placeholder:text-ink-muted focus:outline-none focus:border-ink-secondary"
                />
                <button
                  type="submit"
                  className="px-2.5 py-1.5 border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
                >
                  Find
                </button>
              </div>
              {noteHits.length > 0 && (
                <div className="space-y-1.5 pt-1">
                  {noteHits.map((h, i) => (
                    <div
                      key={i}
                      className="p-2 bg-obsidian-950 border border-obsidian-700 rounded text-[11.5px]"
                    >
                      <div className="font-mono text-ink-muted mb-0.5">
                        {h.filename} p.{h.page_number}
                      </div>
                      <div className="text-ink-secondary line-clamp-3">
                        {h.excerpt}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </form>

            <div className="space-y-2">
              <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                Indexed Files ({notes.length})
              </div>
              {notes.length === 0 ? (
                <div className="text-ink-muted text-[12px]">
                  No notes indexed yet. Upload a PDF, PPTX, DOCX, or TXT to ask grounded questions with citations.
                </div>
              ) : (
                notes.map((doc) => (
                  <div
                    key={doc.id}
                    className="p-2.5 bg-obsidian-950 border border-obsidian-700 rounded space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-ink-primary truncate font-medium">
                          {doc.filename}
                        </div>
                        <div className="text-[11px] font-mono text-ink-muted">
                          {doc.subject} / {doc.page_count}p / {doc.chunk_count} chunks
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.deleteNote(doc.id);
                          onRefreshNotes();
                        }}
                        className="p-1 text-ink-muted hover:text-red-400"
                        title="Delete document"
                      >
                        <IconTrash />
                      </button>
                    </div>
                    {doc.chunk_count === 0 ? (
                      <div className="text-[11px] text-amber-400 font-mono">
                        0 text chunks extracted (likely scanned image PDF).
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {(
                          [
                            ["summarize", "Summarize"],
                            ["mcq", "MCQs"],
                            ["flashcards", "Flashcards"],
                            ["exam", "Exam Ans"],
                          ] as const
                        ).map(([act, label]) => (
                          <button
                            key={act}
                            type="button"
                            onClick={() => onQuickNoteAction(doc, act)}
                            className="px-2 py-0.5 text-[11px] font-mono border border-obsidian-700 bg-obsidian-900 rounded text-ink-secondary hover:text-ink-primary hover:border-obsidian-600"
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </>
        )}

        {tab === "planner" && (
          <>
            <form
              onSubmit={handleAddTask}
              className="border border-obsidian-700 bg-obsidian-950 rounded p-3 space-y-2"
            >
              <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                Add Deadline / Study Task
              </div>
              <input
                type="text"
                value={taskTitle}
                onChange={(e) => setTaskTitle(e.target.value)}
                placeholder="Task or exam title"
                className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary placeholder:text-ink-muted focus:outline-none focus:border-ink-secondary"
              />
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  type="text"
                  value={taskSubject}
                  onChange={(e) => setTaskSubject(e.target.value)}
                  placeholder="Subject"
                  className="px-2 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
                <select
                  value={taskType}
                  onChange={(e) => setTaskType(e.target.value)}
                  className="px-2 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                >
                  <option value="study">Study</option>
                  <option value="exam">Exam</option>
                  <option value="assignment">Assignment</option>
                  <option value="dsa">DSA</option>
                  <option value="reminder">Reminder</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  type="date"
                  value={taskDue}
                  onChange={(e) => setTaskDue(e.target.value)}
                  className="px-2 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
                <select
                  value={taskPriority}
                  onChange={(e) => setTaskPriority(e.target.value)}
                  className="px-2 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                >
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
              <button
                type="submit"
                className="w-full py-1.5 bg-ink-primary text-obsidian-950 font-medium rounded hover:opacity-90"
              >
                Add Task
              </button>
            </form>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                  Tasks ({tasks.filter((t) => t.status !== "done").length} open)
                </span>
                <button
                  type="button"
                  onClick={handleBuildSchedule}
                  className="px-2 py-1 text-[11px] font-mono border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
                >
                  Build Schedule
                </button>
              </div>

              {tasks.map((task) => (
                <label
                  key={task.id}
                  className="flex items-start gap-2.5 p-2.5 bg-obsidian-950 border border-obsidian-700 rounded cursor-pointer hover:border-obsidian-600"
                >
                  <input
                    type="checkbox"
                    checked={task.status === "done"}
                    onChange={async () => {
                      await api.updateTaskStatus(
                        task.id,
                        task.status === "done" ? "pending" : "done"
                      );
                      onRefreshTasks();
                    }}
                    className="mt-1 accent-ink-primary"
                  />
                  <div className="min-w-0 flex-1">
                    <div
                      className={`text-[12.5px] ${
                        task.status === "done"
                          ? "line-through text-ink-muted"
                          : "text-ink-primary"
                      }`}
                    >
                      {task.title}
                    </div>
                    <div className="text-[11px] font-mono text-ink-muted">
                      {task.subject} / {task.task_type} / {task.priority}
                      {task.due_date ? ` / due ${task.due_date}` : ""}
                    </div>
                  </div>
                </label>
              ))}
            </div>

            {schedulePreview.length > 0 && (
              <div className="space-y-2 pt-2 border-t border-obsidian-700">
                <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                  4-Day Study Plan
                </div>
                {schedulePreview.map((d) => (
                  <div
                    key={d.day}
                    className="p-2.5 bg-obsidian-950 border border-obsidian-700 rounded space-y-1"
                  >
                    <div className="text-[11.5px] font-mono text-ink-primary">
                      {d.day}
                    </div>
                    {d.classes && d.classes.length > 0 && (
                      <div className="text-[11px] font-mono text-ink-muted">
                        Classes: {d.classes.join(", ")}
                      </div>
                    )}
                    {d.study_blocks.map((b, i) => (
                      <div key={i} className="text-[11.5px] text-ink-secondary">
                        - {b.title} ({b.minutes}m)
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {tab === "profile" && (
          <>
            <form
              onSubmit={handleSaveProfile}
              className="border border-obsidian-700 bg-obsidian-950 rounded p-3 space-y-2.5"
            >
              <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                Long-Term Student Memory
              </div>
              <div>
                <label className="block text-[11px] text-ink-muted mb-1">
                  Name
                </label>
                <input
                  type="text"
                  value={nameInput}
                  onChange={(e) => setNameInput(e.target.value)}
                  className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                <div className="col-span-2">
                  <label className="block text-[11px] text-ink-muted mb-1">
                    Branch
                  </label>
                  <input
                    type="text"
                    value={branchInput}
                    onChange={(e) => setBranchInput(e.target.value)}
                    className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-ink-muted mb-1">
                    Sem
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={8}
                    value={semesterInput}
                    onChange={(e) => setSemesterInput(e.target.value)}
                    className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] text-ink-muted mb-1">
                  Subjects (comma-separated)
                </label>
                <textarea
                  rows={2}
                  value={subjectsInput}
                  onChange={(e) => setSubjectsInput(e.target.value)}
                  className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
              </div>
              <div>
                <label className="block text-[11px] text-ink-muted mb-1">
                  Weak Topics (auto-prioritized in plans)
                </label>
                <textarea
                  rows={2}
                  value={weakInput}
                  onChange={(e) => setWeakInput(e.target.value)}
                  placeholder="e.g. Dynamic Programming, Deadlocks"
                  className="w-full px-2.5 py-1.5 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
              </div>
              <div className="pt-1 border-t border-obsidian-800 space-y-1.5">
                <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                  Weekly Class Timetable
                </div>
                {WEEKDAYS.map((day) => (
                  <div key={day} className="flex items-center gap-2">
                    <span className="w-8 font-mono text-[11px] text-ink-muted">
                      {day}
                    </span>
                    <input
                      type="text"
                      value={timetableInput[day] || ""}
                      onChange={(e) =>
                        setTimetableInput((prev) => ({
                          ...prev,
                          [day]: e.target.value,
                        }))
                      }
                      placeholder="e.g. 9:00 OS, 11:00 DBMS"
                      className="flex-1 px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded text-[11.5px] text-ink-primary placeholder:text-ink-muted"
                    />
                  </div>
                ))}
              </div>
              <button
                type="submit"
                className="w-full py-1.5 bg-ink-primary text-obsidian-950 font-medium rounded hover:opacity-90"
              >
                {profileSaved ? "Saved" : "Save Profile & Timetable"}
              </button>
            </form>

            <form
              onSubmit={handleLogQuiz}
              className="border border-obsidian-700 bg-obsidian-950 rounded p-3 space-y-2"
            >
              <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                Log Quiz Attempt
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  type="text"
                  value={quizSubject}
                  onChange={(e) => setQuizSubject(e.target.value)}
                  placeholder="Subject"
                  className="px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
                <input
                  type="text"
                  value={quizTopic}
                  onChange={(e) => setQuizTopic(e.target.value)}
                  placeholder="Topic"
                  className="px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  type="number"
                  min={0}
                  value={quizCorrect}
                  onChange={(e) => setQuizCorrect(e.target.value)}
                  placeholder="Correct"
                  className="px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
                <input
                  type="number"
                  min={1}
                  value={quizTotal}
                  onChange={(e) => setQuizTotal(e.target.value)}
                  placeholder="Total"
                  className="px-2 py-1 bg-obsidian-900 border border-obsidian-700 rounded text-ink-primary"
                />
              </div>
              <button
                type="submit"
                className="w-full py-1 border border-obsidian-600 bg-obsidian-800 rounded text-ink-primary hover:border-ink-secondary"
              >
                Record Score
              </button>
            </form>

            {analytics && (
              <div className="border border-obsidian-700 bg-obsidian-950 rounded p-3 space-y-2">
                <div className="text-[11px] font-mono uppercase tracking-wider text-ink-muted">
                  Study Telemetry
                </div>
                <div className="grid grid-cols-2 gap-2 text-[12px]">
                  <div className="p-2 bg-obsidian-900 border border-obsidian-800 rounded">
                    <div className="text-[11px] text-ink-muted">Logged Study</div>
                    <div className="font-mono text-ink-primary mt-0.5">
                      {analytics.total_study_minutes} min
                    </div>
                  </div>
                  <div className="p-2 bg-obsidian-900 border border-obsidian-800 rounded">
                    <div className="text-[11px] text-ink-muted">Avg Quiz</div>
                    <div className="font-mono text-ink-primary mt-0.5">
                      {analytics.average_quiz_score !== null
                        ? `${analytics.average_quiz_score}%`
                        : "N/A"}
                    </div>
                  </div>
                </div>
                {analytics.quiz_attempts.length > 0 && (
                  <div className="space-y-1 pt-1">
                    <div className="text-[11px] text-ink-muted">Recent Quizzes</div>
                    {analytics.quiz_attempts.slice(0, 5).map((q) => (
                      <div
                        key={q.id}
                        className="flex justify-between text-[11.5px] font-mono text-ink-secondary"
                      >
                        <span className="truncate">{q.topic}</span>
                        <span>{q.score_pct}%</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
