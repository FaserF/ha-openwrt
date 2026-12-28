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
  onCancel?: () => void;
  cancelling?: boolean;
  onQuickReply?: (choice: string) => void;
  toolbar?: TemplateResult;
}

export interface HaChatSessionItem {
  id: string;
  title: string;
  subtitle?: string;
  meta?: string;
  badge?: string;
  unread?: number;
  pinned?: boolean;
  /** Optional grouping key (project/workspace for AI agents, folder/label for WhatsApp). */
  group?: string;
  /** Optional message/step count for display or empty-chat filtering. */
  stepCount?: number;
  /** True when the session is archived/read-only (no live actions). */
  readOnly?: boolean;
  /** Optional origin tag (e.g. "cli", "acp", "whatsapp"). */
  source?: string;
  /** Optional short initials for avatar rendering (shared with WhatsApp parity). */
  avatarText?: string;
  /** Optional presence dot for WhatsApp contacts / live sessions. */
  online?: boolean;
}

export interface HaChatMasterDetailOptions {
  sessions: ReadonlyArray<HaChatSessionItem>;
  activeSessionId: string;
  messages: ReadonlyArray<HaChatMessage>;
  composer: HaChatComposerOptions;
  sidebarTitle?: string;
  searchValue?: string;
  searchPlaceholder?: string;
  searchMeta?: string;
  sidebarFilters?: TemplateResult;
  groupByProject?: boolean;
  collapsedGroups?: ReadonlySet<string> | ReadonlyArray<string>;
  onToggleGroup?: (group: string) => void;
  showAvatar?: boolean;
  onSearch?: (value: string) => void;
  onSelectSession: (id: string) => void;
  onNewSession?: () => void;
  onPinSession?: (id: string, nextPinned: boolean) => void;
  onRenameSession?: (id: string, currentTitle: string) => void;
  onDeleteSession?: (id: string) => void;
  headerTitle?: string;
  headerSubtitle?: string;
  headerActions?: TemplateResult;
  readOnlyBanner?: TemplateResult | string;
  emptyTitle?: string;
  emptySubtitle?: string;
  loading?: boolean;
  loadingHistory?: boolean;
  hasMoreHistory?: boolean;
  onLoadOlder?: () => void;
  onQuickReply?: (choice: string) => void;
  urlParamKey?: string;
  mobileShowDetail?: boolean;
  onMobileBack?: () => void;
}

export function isGroupCollapsed(
  collapsed: ReadonlySet<string> | ReadonlyArray<string> | undefined,
  group: string,
): boolean {
  if (!collapsed) return false;
  return collapsed instanceof Set ? collapsed.has(group) : (collapsed as ReadonlyArray<string>).includes(group);
}

export function initialsOf(title: string): string {
  const parts = title.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] ?? ""}${parts[1][0] ?? ""}`.toUpperCase();
}
