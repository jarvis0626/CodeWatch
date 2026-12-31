import { useEffect, useRef, useState } from 'react';
import { Check, Clock3, Copy, CornerDownLeft, LoaderCircle, MessageSquare, RotateCcw, Send, X } from 'lucide-react';
import { apiRequest } from '../hooks/useLiveEvents';
import type { PromptState, SessionInfo } from '../types/events';

export const START_PHRASE = 'Use CodeWatch on this project and wait for my prompts there.';
const LISTEN_OPTIONS = [[0, 'Off'], [10, '10 minutes'], [30, '30 minutes'], [120, '2 hours']] as const;

const statusText = { queued: 'Waiting for your AI', delivered: 'Your AI has it', done: 'Answered', cancelled: 'Cancelled' };

function time(value: string) {
  return new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/** Tell the truth about when a prompt will arrive: the app cannot wake an agent that has stopped. */
export function promptHint(prompts: PromptState, listenMinutes: number) {
  const agent = prompts.agentName || 'Your AI';
  if (prompts.listening) return { tone: 'ready', text: `${agent} is listening. It gets your prompt right away.` };
  if (prompts.items.some((item) => item.status === 'delivered')) return { tone: 'busy', text: `${agent} is working. New prompts arrive with its next CodeWatch update.` };
  return { tone: 'idle', text: listenMinutes
    ? 'No AI is listening yet. A working AI gets your prompt with its next update. To start one, paste the start message into its chat.'
    : 'Listening is off, so prompts only reach an AI that is already working.' };
}

export function PromptPanel({ session, prompts, compact = false, saved = false }: { session: SessionInfo | null; prompts: PromptState; compact?: boolean; saved?: boolean }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [listenMinutes, setListenMinutes] = useState(10);
  const thread = useRef<HTMLOListElement>(null);
  const runId = session?.watching ? session.runId : null;
  const last = prompts.items.at(-1);

  useEffect(() => {
    let active = true;
    apiRequest('/api/prompts').then((data: { listenMinutes: number }) => { if (active) setListenMinutes(data.listenMinutes); }).catch(() => undefined);
    return () => { active = false; };
  }, [runId]);
  useEffect(() => { if (thread.current) thread.current.scrollTop = thread.current.scrollHeight; }, [prompts.items.length, last?.status]);

  async function run(action: () => Promise<unknown>) {
    if (busy) return false;
    setBusy(true); setError('');
    try { await action(); return true; }
    catch (failure) { setError(failure instanceof Error ? failure.message : 'Could not reach CodeWatch. Please try again.'); return false; }
    finally { setBusy(false); }
  }
  async function send(value: string) {
    if (!runId || !value.trim()) return false;
    return run(() => apiRequest('/api/prompts', { runId, text: value.trim() }));
  }
  async function submit() { if (await send(text)) setText(''); }

  if (saved && !prompts.items.length) return null;
  const hint = promptHint(prompts, listenMinutes);
  return <section className={`panel prompt-panel ${compact ? 'prompt-panel-compact' : ''}`} id="prompts" aria-labelledby="prompts-title">
    <header className="panel-header"><h2 id="prompts-title"><MessageSquare size={15} />{saved ? 'Prompts and answers' : 'Prompt your AI'}</h2>
      {!compact && !saved && <label className="prompt-listen">Keep listening for<select value={listenMinutes} disabled={busy} onChange={(event) => {
        const minutes = Number(event.target.value);
        void run(async () => { setListenMinutes((await apiRequest('/api/prompts/listening', { minutes })).listenMinutes); });
      }}>{LISTEN_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}
    </header>
    {prompts.items.length > 0 && <ol className="prompt-thread" ref={thread} aria-label="Prompts and answers" tabIndex={0}>
      {prompts.items.map((item) => <li key={item.id} className={`prompt-${item.status}`}>
        <p className="prompt-text">{item.text}</p>
        <div className="prompt-meta"><span>{item.status === 'queued' ? <Clock3 size={11} /> : item.status === 'done' ? <Check size={11} /> : item.status === 'cancelled' ? <X size={11} /> : <LoaderCircle size={11} />}{saved && item.status === 'queued' ? 'Never picked up' : saved && item.status === 'delivered' ? 'Not answered' : statusText[item.status]} · {time(item.finishedAt ?? item.deliveredAt ?? item.createdAt)}</span>
          {!saved && item.status === 'queued' && <button type="button" disabled={busy || !runId} onClick={() => void run(() => apiRequest(`/api/prompts/${item.id}/cancel`, { runId }))}><X size={11} />Cancel</button>}
          {!saved && item.status !== 'queued' && <button type="button" disabled={busy || !runId} onClick={() => void send(item.text)}><RotateCcw size={11} />Send again</button>}</div>
        {item.reply && <div className="prompt-reply"><strong>{item.agentName || 'Your AI'}</strong><p>{item.reply}</p></div>}
      </li>)}
    </ol>}
    {!saved && <><form className="prompt-composer" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <label className="sr-only" htmlFor="agent-prompt">Prompt for your AI</label>
      <textarea id="agent-prompt" rows={compact ? 2 : 3} maxLength={8000} value={text} disabled={!runId} onChange={(event) => setText(event.target.value)}
        placeholder={runId ? 'Tell your AI what to do next' : 'Watch a project first'} onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void submit(); }
        }} />
      <button className="button primary-button" type="submit" disabled={busy || !runId || !text.trim()}>{busy ? <LoaderCircle className="spin" size={14} /> : <Send size={14} />}Send</button>
    </form>
    <div className="prompt-hint"><span className={`prompt-signal prompt-signal-${hint.tone}`} /><p role="status">{runId ? hint.text : 'Choose a project folder, then send prompts to the AI working on it.'}</p>
      {runId && hint.tone === 'idle' && listenMinutes > 0 && <button type="button" className="button reset-button" title={START_PHRASE} onClick={async () => {
        try { await navigator.clipboard.writeText(START_PHRASE); setCopied(true); setTimeout(() => setCopied(false), 2000); }
        catch { setError(`Copy is unavailable here. Type this in your AI's chat: ${START_PHRASE}`); }
      }}>{copied ? <Check size={12} /> : <Copy size={12} />}{copied ? 'Copied' : 'Copy start message'}</button>}
      {!compact && <small><CornerDownLeft size={10} />Enter sends, Shift+Enter adds a line</small>}
    </div></>}
    {error && <p className="inline-error prompt-error" role="alert">{error}</p>}
  </section>;
}
