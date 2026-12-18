export interface AstraState {
  preferences: Record<string, string>;
  tasks: { id: string; title: string; done: boolean; createdAt: string }[];
  reminders: { id: string; title: string; dueAt: string; repeat: string; active: boolean }[];
  approvals: {
    id: string; action: string; risk: string; consequence: string;
    status: string; createdAt: string; expiresAt: string; snoozedUntil: string | null;
  }[];
  followups: { id: string; who: string; about: string; status: string; createdAt: string }[];
  notes: { id: string; text: string; at: string }[];
}

export interface HandleResult {
  state: AstraState;
  tool: string;
  reply: string;
  verified: boolean;
  mode: string;
}

export function blankState(): AstraState;
export function handle(
  state: AstraState,
  command: string,
  options?: { now?: Date; geminiAnswer?: string | null; mode?: string }
): HandleResult;
export function safeCalculate(expression: string): number;
export function extractiveSummary(
  text: string,
  maxSentences?: number
): { line: number; text: string }[];
export const HELP_TEXT: string;
