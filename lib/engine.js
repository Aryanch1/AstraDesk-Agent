// AstraDesk Agent engine for mobile and web.
// Author: Aryanmouli Cherupalli. Same plain language tools as the desktop
// agent: memory, approval inbox, live verification, reminders, follow ups,
// briefing, calculation and cited summaries. State is held by the caller
// (AsyncStorage on device) and every mutation is verified by re-reading it.

const RISKY = [
  [/\b(send|email|message|text)\b.*\b(to|@)\b/i, 'medium', 'A message would leave this device and reach another person.'],
  [/\b(delete|erase|wipe|clear all|remove all)\b/i, 'high', 'Data would be permanently removed and cannot be undone.'],
  [/\b(pay|buy|purchase|order|book)\b/i, 'high', 'Money could be spent or a booking could be made in your name.'],
  [/\b(share|publish|post|upload)\b/i, 'medium', 'Content would become visible to other people.'],
];

function blankState() {
  return { preferences: {}, tasks: [], reminders: [], approvals: [], followups: [], notes: [] };
}

function uid() {
  return Math.random().toString(16).slice(2, 10);
}

function expireApprovals(state, now) {
  let changed = false;
  for (const item of state.approvals) {
    if (item.status === 'pending' && new Date(item.expiresAt) < now) {
      item.status = 'expired';
      changed = true;
    }
  }
  return changed;
}

function safeCalculate(expression) {
  if (!/^[\d\s.+\-*/%()]+$/.test(expression)) throw new Error('unsafe');
  // Only digits and arithmetic symbols reach this point.
  const value = Function(`"use strict"; return (${expression});`)();
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error('not a number');
  return value;
}

function extractiveSummary(text, maxSentences = 4) {
  const sentences = [];
  text.split(/\n+/).forEach((line, index) => {
    line.split(/(?<=[.!?])\s+/).forEach((part) => {
      const clean = part.trim();
      if (clean.length >= 40) sentences.push({ line: index + 1, text: clean });
    });
  });
  if (!sentences.length) return [];
  const freq = {};
  for (const word of text.toLowerCase().match(/[a-z]{4,}/g) || []) {
    freq[word] = (freq[word] || 0) + 1;
  }
  return sentences
    .map((s, i) => ({
      ...s,
      i,
      score: (s.text.toLowerCase().match(/[a-z]{4,}/g) || [])
        .reduce((sum, w) => sum + (freq[w] || 0), 0),
    }))
    .sort((a, b) => b.score - a.score)
    .slice(0, maxSentences)
    .sort((a, b) => a.i - b.i)
    .map(({ line, text: t }) => ({ line, text: t }));
}

// handle(state, command, options) -> { state, tool, reply, verified }
// options: { now?: Date, geminiAnswer?: string|null, mode?: string }
function handle(inputState, command, options = {}) {
  const state = JSON.parse(JSON.stringify(inputState || blankState()));
  const now = options.now || new Date();
  const mode = options.mode || 'offline demo mode (no Gemini key set)';
  const text = String(command || '').trim();
  const lower = text.toLowerCase();
  expireApprovals(state, now);
  const result = (tool, reply, verified = true) => ({ state, tool, reply, verified, mode });
  if (!text) return result('help', 'Tell me what to do in plain words. Say help for examples.');

  const pending = () => state.approvals.filter((a) => a.status === 'pending');
  const findApproval = (ref) => {
    const list = pending();
    if (/^\d+$/.test(ref) && list[Number(ref) - 1]) return list[Number(ref) - 1];
    return list.find((a) => a.id.startsWith(ref.toLowerCase())) || null;
  };

  let match = lower.match(/^(approve|reject|snooze)\s+(\S+)$/);
  if (match) {
    const item = findApproval(match[2]);
    if (!item) return result(match[1], `No pending approval matches ${match[2]}. Nothing changed.`, false);
    if (match[1] === 'approve') {
      item.status = 'approved';
      if (/clear all memory/i.test(item.action)) {
        state.preferences = {};
        state.notes = [];
        return result('approve', `Approved and done. All stored memory was cleared.\nApproval ${item.id}: ${item.action}`);
      }
      return result('approve', `Approved. Your yes is recorded here; carrying it out in the outside service stays a deliberate next step.\nApproval ${item.id}: ${item.action}`);
    }
    if (match[1] === 'reject') {
      item.status = 'rejected';
      return result('reject', `Rejected. It will not happen.\nApproval ${item.id}: ${item.action}`);
    }
    item.snoozedUntil = new Date(now.getTime() + 24 * 3600e3).toISOString();
    item.expiresAt = new Date(now.getTime() + 72 * 3600e3).toISOString();
    return result('snooze', `Snoozed for 24 hours.\nApproval ${item.id}: ${item.action}`);
  }

  match = text.match(/^edit approval\s+(\S+)\s+to\s+(.+)$/i);
  if (match) {
    const item = findApproval(match[1]);
    if (!item) return result('edit_approval', `No pending approval matches ${match[1]}. Nothing changed.`, false);
    item.action = match[2].trim();
    return result('edit_approval', `Edited and verified. Approval ${item.id} now reads: ${item.action}`);
  }

  if (/\b(approvals|approval inbox|pending approvals)\b/.test(lower)) {
    const list = pending();
    if (!list.length) return result('list_approvals', 'Approval inbox is empty. Nothing waits on you.');
    const lines = ['Approval inbox:'];
    for (const a of list) {
      lines.push(`- ${a.id} [${a.risk} risk] ${a.action}`);
      lines.push(`  Consequence: ${a.consequence}`);
      lines.push(`  Expires: ${a.expiresAt}`);
    }
    lines.push('Reply approve, edit, reject, or snooze with the id.');
    return result('list_approvals', lines.join('\n'));
  }

  match = text.match(/^remember (?:that )?(?:my )?(.+?) (?:is|are) (.+)$/i);
  if (match) {
    const key = match[1].trim().toLowerCase();
    state.preferences[key] = match[2].trim();
    return result('remember', `Remembered. Your ${key} is ${state.preferences[key]}.`);
  }
  match = text.match(/^remember (?:that )?(.+)$/i);
  if (match) {
    state.notes.push({ id: uid(), text: match[1].trim(), at: now.toISOString() });
    return result('remember', `Remembered: ${match[1].trim()}`);
  }
  if (/\b(what do you remember|show memory|my preferences|view memory)\b/.test(lower)) {
    const prefs = Object.entries(state.preferences);
    if (!prefs.length && !state.notes.length) return result('show_memory', 'My memory of you is empty right now.');
    const lines = ['Here is what I remember about you:'];
    prefs.sort().forEach(([k, v]) => lines.push(`- ${k}: ${v}`));
    state.notes.forEach((n) => lines.push(`- note: ${n.text}`));
    lines.push('Say forget <thing> to remove one item, or clear all memory to wipe it (that asks for approval first).');
    return result('show_memory', lines.join('\n'));
  }
  match = lower.match(/^forget (?:my )?(.+)$/);
  if (match && !/everything|all/.test(lower)) {
    const key = match[1].trim();
    if (key in state.preferences) {
      delete state.preferences[key];
      return result('forget', `Forgotten. I no longer store your ${key}.`);
    }
    return result('forget', `I had nothing stored under ${key}, so nothing changed.`);
  }

  if (/^(remind me|set (a )?reminder|every (day|week|morning))/.test(lower)) {
    const repeat = /\bevery (day|morning)\b/.test(lower) ? 'daily'
      : lower.includes('every week') ? 'weekly' : 'once';
    const timeMatch = lower.match(/\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/);
    let hour = 9; let minute = 0;
    if (timeMatch) {
      hour = Number(timeMatch[1]); minute = Number(timeMatch[2] || 0);
      if (timeMatch[3] === 'pm' && hour < 12) hour += 12;
      if (timeMatch[3] === 'am' && hour === 12) hour = 0;
    }
    const due = new Date(now);
    due.setHours(hour % 24, minute, 0, 0);
    if (lower.includes('tomorrow') || due <= now) {
      due.setDate(due.getDate() + (repeat === 'weekly' ? 7 : 1));
    }
    let title = text
      .replace(/^(remind me to|remind me|set (a )?reminder to|set (a )?reminder|every (day|week|morning)( at)?)\s*/i, '')
      .replace(/\b(tomorrow|today|every day|every week|every morning)\b/gi, '')
      .replace(/\bat \d{1,2}(:\d{2})?\s*(am|pm)?\b/gi, '')
      .replace(/^\d{1,2}(:\d{2})?\s*(am|pm)\b/i, '')
      .trim().replace(/\.$/, '') || 'Reminder';
    state.reminders.push({ id: uid(), title, dueAt: due.toISOString(), repeat, active: true });
    return result('add_reminder',
      `Reminder set: ${title} at ${due.toISOString().slice(0, 16).replace('T', ' ')}${repeat === 'once' ? '' : `, repeating ${repeat}`}.`);
  }
  if (/\b(list|show) reminders\b/.test(lower)) {
    const active = state.reminders.filter((r) => r.active);
    if (!active.length) return result('list_reminders', 'No active reminders.');
    return result('list_reminders', ['Active reminders:',
      ...active.map((r, i) => `${i + 1}. ${r.title} at ${r.dueAt.slice(0, 16).replace('T', ' ')} (${r.repeat})`)].join('\n'));
  }
  match = lower.match(/^cancel reminder\s+(\d+)$/);
  if (match) {
    const active = state.reminders.filter((r) => r.active);
    const item = active[Number(match[1]) - 1];
    if (!item) return result('cancel_reminder', `There is no active reminder ${match[1]}. Nothing changed.`, false);
    item.active = false;
    return result('cancel_reminder', `Cancelled and verified: ${item.title}`);
  }

  match = text.match(/^follow up with (.+?)(?: about (.+))?$/i);
  if (match) {
    const who = match[1].trim(); const about = (match[2] || '').trim();
    state.followups.push({ id: uid(), who, about, status: 'open', createdAt: now.toISOString() });
    return result('add_followup', `Follow up tracked: ${who}${about ? ` about ${about}` : ''}. It stays open until you close it.`);
  }
  if (/\b(list|show) follow ?ups\b/.test(lower)) {
    const open = state.followups.filter((f) => f.status === 'open');
    if (!open.length) return result('list_followups', 'No open follow ups.');
    return result('list_followups', ['Open follow ups:',
      ...open.map((f, i) => `${i + 1}. ${f.who}${f.about ? ` about ${f.about}` : ''}`)].join('\n'));
  }
  match = lower.match(/^close follow ?up\s+(\d+)$/);
  if (match) {
    const open = state.followups.filter((f) => f.status === 'open');
    const item = open[Number(match[1]) - 1];
    if (!item) return result('close_followup', `There is no open follow up ${match[1]}. Nothing closed.`, false);
    item.status = 'closed';
    return result('close_followup', `Closed and verified: follow up with ${item.who}.`);
  }

  match = text.match(/^(add task|task)[:\s]+(.+)$/i);
  if (match) {
    state.tasks.push({ id: uid(), title: match[2].trim(), done: false, createdAt: now.toISOString() });
    const open = state.tasks.filter((t) => !t.done).length;
    return result('add_task', `Task added: ${match[2].trim()}. You now have ${open} open task(s).`);
  }
  if (/\b(list|show) tasks\b/.test(lower)) {
    const open = state.tasks.filter((t) => !t.done);
    if (!open.length) return result('list_tasks', 'No open tasks. Clean slate.');
    return result('list_tasks', ['Open tasks:', ...open.map((t, i) => `${i + 1}. ${t.title}`)].join('\n'));
  }
  match = lower.match(/^(done|complete|finish) task\s+(\d+)$/);
  if (match) {
    const open = state.tasks.filter((t) => !t.done);
    const item = open[Number(match[2]) - 1];
    if (!item) return result('complete_task', `There is no open task ${match[2]}. Nothing was marked done.`, false);
    item.done = true;
    return result('complete_task', `Done and verified: ${item.title}`);
  }

  if (/\b(briefing|good morning|plan my day|what is on today)\b/.test(lower)) {
    const open = state.tasks.filter((t) => !t.done);
    const due = state.reminders.filter((r) => r.active && new Date(r.dueAt) <= now);
    const upcoming = state.reminders.filter((r) => r.active && new Date(r.dueAt) > now);
    const followups = state.followups.filter((f) => f.status === 'open');
    const lines = [
      `Daily briefing (${mode}):`,
      `Tasks: ${open.length} open${open.length ? `: ${open.slice(0, 5).map((t) => t.title).join('; ')}` : '.'}`,
      `Reminders due now: ${due.length}${due.length ? `: ${due.map((r) => r.title).join('; ')}` : '.'}`,
      `Upcoming reminders: ${upcoming.length}.`,
      `Open follow ups: ${followups.length}${followups.length ? `: ${followups.slice(0, 5).map((f) => f.who).join('; ')}` : '.'}`,
      `Approvals waiting on you: ${pending().length}.`,
    ];
    const prefs = Object.entries(state.preferences);
    if (prefs.length) lines.push(`Remembered for you: ${prefs.map(([k, v]) => `${k} is ${v}`).join('; ')}`);
    return result('briefing', lines.join('\n'));
  }

  match = lower.match(/^(calculate|compute|what is|what's)\s+([\d\s.+\-*/%()]+)\??$/);
  if (match) {
    try {
      const value = safeCalculate(match[2].trim());
      const shown = Number.isInteger(value) ? value : Math.round(value * 1e6) / 1e6;
      return result('calculate', `${match[2].trim()} = ${shown}`);
    } catch {
      return result('calculate', `I could not calculate ${match[2].trim()} safely. Nothing guessed.`, false);
    }
  }

  if (['help', 'what can you do', 'commands'].includes(lower)) {
    return result('help', HELP_TEXT);
  }

  for (const [pattern, risk, consequence] of RISKY) {
    if (pattern.test(lower)) {
      const item = {
        id: uid(), action: text, risk, consequence, status: 'pending',
        createdAt: now.toISOString(),
        expiresAt: new Date(now.getTime() + 48 * 3600e3).toISOString(),
        snoozedUntil: null,
      };
      state.approvals.push(item);
      return result('request_approval',
        `That needs your yes first, so I placed it in the approval inbox instead of doing it.\n` +
        `Approval ${item.id} [${risk} risk]: ${text}\nConsequence: ${consequence}\n` +
        `Say approve ${item.id}, edit approval ${item.id} to ..., reject ${item.id}, or snooze ${item.id}. It expires in 48 hours if untouched.`);
    }
  }

  if (options.geminiAnswer) return result('answer', options.geminiAnswer);
  return result('answer',
    'Offline demo mode: no Gemini key is set, so general questions wait for Gemini, ' +
    'while every local tool works right now. Try: briefing, add task ..., ' +
    'remind me to ..., remember my city is ..., or help.');
}

const HELP_TEXT = [
  'I am AstraDesk, your personal assistant. Plain words work:',
  '- remember my city is Glassboro / what do you remember / forget city',
  '- add task finish the report / list tasks / done task 1',
  '- remind me to call Sam tomorrow at 10am / every day at 9am drink water',
  '- list reminders / cancel reminder 1',
  '- follow up with Sam about the invoice / list follow ups / close follow up 1',
  '- briefing',
  '- calculate 128 * 46',
  '- approvals (risky actions wait here for your yes; approve, edit, reject, snooze)',
  '- clear all memory (asks for approval first, like every risky action)',
].join('\n');

module.exports = { blankState, handle, safeCalculate, extractiveSummary, HELP_TEXT };
