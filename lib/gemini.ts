// Gemini governing layer for AstraDesk mobile and web.
// Author: Aryanmouli Cherupalli. On web the question goes through the
// /api/ask endpoint, which reads GEMINI_API_KEY from the server
// environment. On mobile the user pastes their own free key (stored only
// on the device) and the app calls Gemini directly. No key anywhere
// means clearly labelled offline demo mode, and every local tool works.

import { Platform } from 'react-native';

export interface GeminiResult {
  mode: 'live' | 'demo';
  text: string | null;
}

export async function geminiAnswer(
  question: string,
  preferences: Record<string, string>,
  userKey?: string
): Promise<GeminiResult> {
  const prompt =
    'You are AstraDesk, a personal assistant built by Aryanmouli Cherupalli. ' +
    `Known user preferences: ${JSON.stringify(preferences)}. ` +
    'Answer in plain words, never invent facts, say when unsure.\n\nUser: ' +
    question;

  if (userKey && userKey.trim()) {
    try {
      const response = await fetch(
        'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'x-goog-api-key': userKey.trim() },
          body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
        }
      );
      if (!response.ok) throw new Error(`status ${response.status}`);
      const payload = await response.json();
      return { mode: 'live', text: payload.candidates[0].content.parts[0].text };
    } catch {
      return { mode: 'demo', text: null };
    }
  }

  if (Platform.OS === 'web') {
    try {
      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, preferences }),
      });
      if (response.ok) {
        const payload = await response.json();
        return { mode: payload.mode === 'live' ? 'live' : 'demo', text: payload.text || null };
      }
    } catch {
      // fall through to demo
    }
  }
  return { mode: 'demo', text: null };
}
