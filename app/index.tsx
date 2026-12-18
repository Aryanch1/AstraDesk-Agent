// AstraDesk Agent mobile and web app.
// Author: Aryanmouli Cherupalli. Plain language commands, memory,
// approval inbox with one tap actions, reminders, follow ups, daily
// briefing, and voice where the platform allows, with typed fallback.

import AsyncStorage from '@react-native-async-storage/async-storage';
import { useEffect, useRef, useState } from 'react';
import {
  Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View,
} from 'react-native';
import { blankState, handle } from '../lib/engine';
import type { AstraState } from '../lib/engine';
import { geminiAnswer } from '../lib/gemini';

const STATE_KEY = 'astradesk-state-v1';
const KEY_KEY = 'astradesk-gemini-key';

interface Message { who: 'you' | 'astra'; text: string; meta?: string }

const QUICK = [
  ['Briefing', 'briefing'],
  ['Tasks', 'list tasks'],
  ['Reminders', 'list reminders'],
  ['Approvals', 'approvals'],
  ['Follow ups', 'list follow ups'],
  ['Memory', 'what do you remember'],
  ['Help', 'help'],
] as const;

export default function AstraDeskScreen() {
  const [state, setState] = useState<AstraState>(blankState());
  const [messages, setMessages] = useState<Message[]>([
    { who: 'astra', text: 'I am AstraDesk, your personal assistant. Ask in plain words, or tap a quick action below.' },
  ]);
  const [input, setInput] = useState('');
  const [geminiKey, setGeminiKey] = useState('');
  const [mode, setMode] = useState('offline demo mode (no Gemini key set)');
  const [voiceOut, setVoiceOut] = useState(false);
  const scrollRef = useRef<any>(null);
  const stateRef = useRef(state);
  useEffect(() => { stateRef.current = state; }, [state]);

  useEffect(() => {
    (async () => {
      try {
        const saved = await AsyncStorage.getItem(STATE_KEY);
        if (saved) setState({ ...blankState(), ...JSON.parse(saved) });
        const savedKey = await AsyncStorage.getItem(KEY_KEY);
        if (savedKey) {
          setGeminiKey(savedKey);
          setMode('live (Gemini governing)');
        }
      } catch {
        // fresh start is fine
      }
    })();
  }, []);

  async function persist(next: AstraState) {
    setState(next);
    try {
      await AsyncStorage.setItem(STATE_KEY, JSON.stringify(next));
    } catch {
      // state still lives for this session
    }
  }

  function speak(text: string) {
    if (Platform.OS === 'web' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
    }
  }

  async function run(command: string) {
    const clean = command.trim();
    if (!clean) return;
    setMessages((prev) => [...prev, { who: 'you', text: clean }]);
    // Local tools first. Only general answers reach Gemini.
    let out = handle(stateRef.current, clean, { mode });
    if (out.tool === 'answer') {
      const gemini = await geminiAnswer(clean, stateRef.current.preferences, geminiKey);
      if (gemini.mode === 'live' && gemini.text) {
        setMode('live (Gemini governing)');
        out = handle(stateRef.current, clean, {
          mode: 'live (Gemini governing)', geminiAnswer: gemini.text,
        });
      } else if (geminiKey) {
        out = { ...out, reply: 'Your Gemini key could not be used, so I answered in offline demo mode. ' + out.reply, verified: false };
      }
    }
    // Live verification: re-read what was persisted and confirm it matches.
    await persist(out.state);
    let verified = out.verified;
    try {
      const reread = await AsyncStorage.getItem(STATE_KEY);
      if (reread) verified = verified && JSON.stringify(JSON.parse(reread)) === JSON.stringify(out.state);
    } catch {
      verified = false;
    }
    setMessages((prev) => [...prev, {
      who: 'astra',
      text: out.reply,
      meta: `${out.tool} · ${verified ? 'verified against stored state' : 'not verified'} · ${out.mode}`,
    }]);
    if (voiceOut) speak(out.reply);
    setTimeout(() => scrollRef.current?.scrollToEnd({ animated: true }), 80);
  }

  function voiceInput() {
    if (Platform.OS !== 'web' || typeof window === 'undefined') {
      setMessages((prev) => [...prev, {
        who: 'astra',
        text: 'Voice input uses your browser voice on the web version. Here, typed input works everywhere.',
      }]);
      return;
    }
    const Recognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Recognition) {
      setMessages((prev) => [...prev, {
        who: 'astra',
        text: 'This browser offers no voice input, so typed input is the fallback.',
      }]);
      return;
    }
    const recognition = new Recognition();
    recognition.lang = 'en-US';
    recognition.onresult = (event: any) => {
      const heard = event.results[0][0].transcript;
      run(heard);
    };
    recognition.onerror = () => {
      setMessages((prev) => [...prev, { who: 'astra', text: 'I could not hear that. Type it instead.' }]);
    };
    recognition.start();
  }

  const pending = state.approvals.filter((a) => a.status === 'pending');
  const openTasks = state.tasks.filter((t) => !t.done).length;
  const openFollowups = state.followups.filter((f) => f.status === 'open').length;

  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Text style={styles.title}>AstraDesk</Text>
        <Text style={styles.subtitle}>Your personal assistant, in plain words</Text>
        <Text style={styles.mode}>{mode}</Text>
        <View style={styles.stats}>
          <Text style={styles.stat}>{openTasks} open tasks</Text>
          <Text style={styles.stat}>{pending.length} approvals waiting</Text>
          <Text style={styles.stat}>{openFollowups} open follow ups</Text>
        </View>
      </View>

      <ScrollView ref={scrollRef} style={styles.chat} contentContainerStyle={styles.chatContent}>
        {messages.map((message, index) => (
          <View key={index} style={[styles.bubble, message.who === 'you' ? styles.you : styles.astra]}>
            <Text style={styles.bubbleText}>{message.text}</Text>
            {message.meta ? <Text style={styles.meta}>{message.meta}</Text> : null}
          </View>
        ))}

        {pending.length > 0 && (
          <View style={styles.inbox}>
            <Text style={styles.inboxTitle}>Approval inbox</Text>
            {pending.map((item) => (
              <View key={item.id} style={styles.approval}>
                <Text style={styles.approvalAction}>
                  [{item.risk} risk] {item.action}
                </Text>
                <Text style={styles.approvalMeta}>Consequence: {item.consequence}</Text>
                <Text style={styles.approvalMeta}>Expires: {item.expiresAt}</Text>
                <View style={styles.approvalButtons}>
                  {(['approve', 'snooze', 'reject'] as const).map((verb) => (
                    <Pressable key={verb} style={styles.smallButton}
                      onPress={() => run(`${verb} ${item.id}`)}>
                      <Text style={styles.smallButtonText}>{verb}</Text>
                    </Pressable>
                  ))}
                </View>
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.quickRow}>
        {QUICK.map(([label, command]) => (
          <Pressable key={label} style={styles.quick} onPress={() => run(command)}>
            <Text style={styles.quickText}>{label}</Text>
          </Pressable>
        ))}
      </ScrollView>

      <View style={styles.inputRow}>
        <TextInput
          style={styles.input}
          value={input}
          onChangeText={setInput}
          placeholder="Ask in plain words..."
          placeholderTextColor="#7c88ad"
          onSubmitEditing={() => { run(input); setInput(''); }}
          returnKeyType="send"
        />
        <Pressable style={styles.ask} onPress={() => { run(input); setInput(''); }}>
          <Text style={styles.askText}>Ask</Text>
        </Pressable>
        <Pressable style={styles.voice} onPress={voiceInput}>
          <Text style={styles.voiceText}>Voice</Text>
        </Pressable>
        <Pressable style={styles.voice} onPress={() => setVoiceOut((v) => !v)}>
          <Text style={styles.voiceText}>{voiceOut ? 'Spoken on' : 'Spoken off'}</Text>
        </Pressable>
      </View>

      <View style={styles.keyRow}>
        <TextInput
          style={styles.keyInput}
          value={geminiKey}
          onChangeText={async (value) => {
            setGeminiKey(value);
            setMode(value.trim() ? 'live (Gemini governing)' : 'offline demo mode (no Gemini key set)');
            try { await AsyncStorage.setItem(KEY_KEY, value); } catch { /* session only */ }
          }}
          placeholder="Optional: paste your free Gemini key (stored only on this device)"
          placeholderTextColor="#7c88ad"
          secureTextEntry
          autoCapitalize="none"
        />
      </View>
      <Text style={styles.footer}>Built by Aryanmouli Cherupalli · MIT License</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#0B1020', paddingHorizontal: 18, paddingTop: 28 },
  header: { marginBottom: 12 },
  title: { fontFamily: 'SpaceGrotesk_700Bold', fontSize: 34, color: '#EEF1FF' },
  subtitle: { fontFamily: 'Inter_400Regular', fontSize: 14, color: '#9AA6C7', marginTop: 2 },
  mode: { fontFamily: 'Inter_600SemiBold', fontSize: 12, color: '#6EE7C8', marginTop: 8 },
  stats: { flexDirection: 'row', gap: 14, marginTop: 8, flexWrap: 'wrap' },
  stat: { fontFamily: 'Inter_600SemiBold', fontSize: 12, color: '#C7CFF2' },
  chat: { flex: 1 },
  chatContent: { paddingBottom: 14, gap: 10 },
  bubble: { borderRadius: 16, padding: 13, maxWidth: '92%' },
  you: { alignSelf: 'flex-end', backgroundColor: '#23406B' },
  astra: { alignSelf: 'flex-start', backgroundColor: '#151B31' },
  bubbleText: { fontFamily: 'Inter_400Regular', fontSize: 15, lineHeight: 21, color: '#EEF1FF' },
  meta: { fontFamily: 'Inter_400Regular', fontSize: 11, color: '#8B97BE', marginTop: 7 },
  inbox: { backgroundColor: '#1D1730', borderRadius: 16, padding: 14, gap: 12 },
  inboxTitle: { fontFamily: 'SpaceGrotesk_600SemiBold', fontSize: 17, color: '#FFD9A0' },
  approval: { gap: 4 },
  approvalAction: { fontFamily: 'Inter_600SemiBold', fontSize: 14, color: '#EEF1FF' },
  approvalMeta: { fontFamily: 'Inter_400Regular', fontSize: 12, color: '#B9C2E4' },
  approvalButtons: { flexDirection: 'row', gap: 8, marginTop: 6 },
  smallButton: { backgroundColor: '#2A3357', borderRadius: 999, paddingHorizontal: 14, paddingVertical: 7 },
  smallButtonText: { fontFamily: 'Inter_600SemiBold', fontSize: 13, color: '#EEF1FF', textTransform: 'capitalize' },
  quickRow: { flexGrow: 0, marginVertical: 10 },
  quick: { backgroundColor: '#151B31', borderRadius: 999, paddingHorizontal: 15, paddingVertical: 9, marginRight: 8 },
  quickText: { fontFamily: 'Inter_600SemiBold', fontSize: 13, color: '#EEF1FF' },
  inputRow: { flexDirection: 'row', gap: 8, alignItems: 'center' },
  input: {
    flex: 1, backgroundColor: '#151B31', color: '#EEF1FF', borderRadius: 14,
    paddingHorizontal: 14, paddingVertical: 13, fontFamily: 'Inter_400Regular', fontSize: 15,
  },
  ask: { backgroundColor: '#6EE7C8', borderRadius: 14, paddingHorizontal: 18, paddingVertical: 13 },
  askText: { fontFamily: 'Inter_700Bold', fontSize: 14, color: '#06231B' },
  voice: { backgroundColor: '#151B31', borderRadius: 14, paddingHorizontal: 12, paddingVertical: 13 },
  voiceText: { fontFamily: 'Inter_600SemiBold', fontSize: 13, color: '#EEF1FF' },
  keyRow: { marginTop: 10 },
  keyInput: {
    backgroundColor: '#10162A', color: '#EEF1FF', borderRadius: 12,
    paddingHorizontal: 14, paddingVertical: 10, fontFamily: 'Inter_400Regular', fontSize: 13,
  },
  footer: { fontFamily: 'Inter_400Regular', fontSize: 11, color: '#7C88AD', textAlign: 'center', paddingVertical: 12 },
});
