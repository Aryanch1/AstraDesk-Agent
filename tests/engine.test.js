// Trial tests for the AstraDesk mobile and web engine.
// Author: Aryanmouli Cherupalli. Run with: npm test

const test = require('node:test');
const assert = require('node:assert');
const { blankState, handle, safeCalculate, extractiveSummary } = require('../lib/engine');

function run(state, command, options) {
  const out = handle(state, command, options);
  return out;
}

test('memory persists in state, views and forgets', () => {
  let out = run(blankState(), 'remember my city is Glassboro');
  assert.equal(out.verified, true);
  out = run(out.state, 'what do you remember');
  assert.match(out.reply, /city: Glassboro/);
  out = run(out.state, 'forget city');
  assert.equal(out.verified, true);
  out = run(out.state, 'what do you remember');
  assert.match(out.reply, /empty/);
});

test('clear all memory needs approval, then clears', () => {
  let out = run(blankState(), 'remember my name is Aryan');
  out = run(out.state, 'clear all memory');
  assert.equal(out.tool, 'request_approval');
  const id = out.state.approvals[0].id;
  out = run(out.state, 'what do you remember');
  assert.match(out.reply, /Aryan/);
  out = run(out.state, `approve ${id}`);
  assert.match(out.reply, /cleared/);
  out = run(out.state, 'what do you remember');
  assert.match(out.reply, /empty/);
});

test('approval inbox edit, snooze, reject, expiry', () => {
  let out = run(blankState(), 'send email to sam@example.com about the invoice');
  assert.match(out.reply, /medium risk/);
  const id = out.state.approvals[0].id;
  out = run(out.state, `edit approval ${id} to send email to sam@example.com about the revised invoice`);
  assert.match(out.reply, /revised/);
  out = run(out.state, `snooze ${id}`);
  assert.match(out.reply, /Snoozed/);
  out = run(out.state, `reject ${id}`);
  assert.match(out.reply, /will not happen/);
  out = run(out.state, 'pay the electricity bill');
  const later = new Date(Date.now() + 49 * 3600e3);
  out = run(out.state, 'approvals', { now: later });
  assert.match(out.reply, /empty/);
});

test('tasks, reminders, follow ups and briefing', () => {
  let out = run(blankState(), 'add task ship the agent');
  out = run(out.state, 'remind me to call Sam tomorrow at 10am');
  assert.match(out.reply, /call Sam/);
  out = run(out.state, 'every day at 9am drink water');
  assert.match(out.reply, /repeating daily/);
  out = run(out.state, 'follow up with Priya about the demo');
  out = run(out.state, 'briefing');
  for (const needle of ['ship the agent', 'Priya', 'Approvals waiting on you: 0']) {
    assert.ok(out.reply.includes(needle), needle);
  }
  out = run(out.state, 'done task 1');
  assert.equal(out.verified, true);
  out = run(out.state, 'cancel reminder 1');
  assert.equal(out.verified, true);
  out = run(out.state, 'close follow up 1');
  assert.equal(out.verified, true);
});

test('calculation is exact and safe', () => {
  assert.equal(safeCalculate('128 * 46'), 5888);
  assert.throws(() => safeCalculate('process.exit()'));
  const out = run(blankState(), 'calculate 128 * 46');
  assert.match(out.reply, /5888/);
});

test('extractive summary cites real lines only', () => {
  const text = 'The launch moved to Friday because the payment review needs one more day.\n' +
    'Short.\nCustomers asked for clearer invoices and faster refunds this quarter.';
  const picks = extractiveSummary(text);
  assert.ok(picks.length >= 1);
  assert.ok(picks.every((p) => text.includes(p.text)));
});

test('offline demo labelled, Gemini answer used when provided', () => {
  let out = run(blankState(), 'why is the sky blue');
  assert.match(out.reply, /Offline demo mode/);
  out = run(blankState(), 'why is the sky blue',
    { geminiAnswer: 'Because air scatters blue light most.', mode: 'live (Gemini governing)' });
  assert.match(out.reply, /scatters blue light/);
});
