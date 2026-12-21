import type { TemplateResult } from "lit";

export interface HaChatStep {
  title: string;
  status: "pending" | "in_progress" | "done" | "skipped" | "failed";
}

export interface HaChatToolCall {
  name: string;
  summary?: string;
  status?: "running" | "done" | "error";
}

export interface HaChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  author?: string;
  text: string;
  timestamp?: string;
  status?: "sending" | "sent" | "error" | "streaming";
  meta?: string;
  steps?: HaChatStep[];
  toolGroup?: HaChatToolCall[];
  reasoning?: string;
  diff?: string;
  quickReplies?: string[];
  attachments?: Array<{ name: string; kind?: string }>;
}

export interface HaChatComposerOptions {
  value: string;
  placeholder?: string;
  disabled?: boolean;
  sending?: boolean;
  sendLabel?: string;
  voiceEnabled?: boolean;
  listening?: boolean;
  onToggleVoice?: () => void;
  onInput: (val: string) => void;
  onSend: () => void;
  onQuickReply?: (choice: string) => void;
}

export interface HaChatSessionItem {
  id: string;
  title: string;
  subtitle?: string;
  meta?: string;
  badge?: string;
  unread?: number;
  pinned?: boolean;
}

export interface HaChatMasterDetailOptions {
  sessions: ReadonlyArray<HaChatSessionItem>;
  activeSessionId: string;
  messages: ReadonlyArray<HaChatMessage>;
  composer: HaChatComposerOptions;
  sidebarTitle?: string;
  searchValue?: string;
  onSearch?: (value: string) => void;
  onSelectSession: (id: string) => void;
  onNewSession?: () => void;
  headerTitle?: string;
  headerSubtitle?: string;
  headerActions?: TemplateResult;
  emptyTitle?: string;
  emptySubtitle?: string;
  loading?: boolean;
  onQuickReply?: (choice: string) => void;
  urlParamKey?: string;
  mobileShowDetail?: boolean;
  onMobileBack?: () => void;
}
