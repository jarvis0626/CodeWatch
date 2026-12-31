import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, ChevronRight, History, Radio, Trash2 } from 'lucide-react';
import { z } from 'zod';
import { apiRequest } from '../hooks/useLiveEvents';
import { buildReducer, initialState, type BuildState } from '../state/build';
import { liveFrameSchema, type SessionInfo } from '../types/events';

const historySchema = z.object({
  available: z.boolean(), saving: z.boolean(),
  sessions: z.array(z.object({
    runId: z.string(), projectName: z.string(), projectPath: z.string(), connectedAt: z.string(), lastActivityAt: z.string(),
    filesTouched: z.number(), prompts: z.number(), testsPassed: z.number(), testsTotal: z.number(), report: z.string().nullable(),
  })),
});
type Saved = z.infer<typeof historySchema>;

/** A saved session is an ordinary snapshot, so the dashboard shows it exactly as it was. */
export function savedState(frame: unknown): BuildState {
  const snapshot = liveFrameSchema.parse(frame);
  if (snapshot.kind !== 'snapshot' || !snapshot.session) throw new Error('This saved session could not be read.');
  const state = buildReducer(initialState('live'), { type: 'snapshot', ...snapshot });
  return { ...state, connection: 'idle', session: { ...snapshot.session, watching: false }, finishedAt: Date.parse(snapshot.session.lastActivityAt) };
}

export function when(value: string) {
  return new Date(value).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}
const count = (value: number, word: string) => `${value} ${word}${value === 1 ? '' : 's'}`;

export function HistoryPanel({ liveRun, onOpen }: { liveRun: string | null; onOpen: (state: BuildState) => void }) {
  const [saved, setSaved] = useState<Saved | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);
  const load = useCallback(async () => { setSaved(historySchema.parse(await apiRequest('/api/history'))); }, []);
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true); setError('');
    try { await action(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : 'Could not reach CodeWatch. Please try again.'); }
    finally { setBusy(false); }
  }, []);
  // Switching or stopping a project adds its session to the list.
  useEffect(() => { void run(load); }, [run, load, liveRun, open]);
  if (saved && !saved.available) return null;
  const remove = (id: string) => run(async () => {
    setConfirming(null);
    await apiRequest(id === 'all' ? '/api/history/clear' : `/api/history/${id}/delete`, {});
    await load();
  });
  const confirmDelete = (id: string, text: string) => <span className="history-confirm">{text}<button type="button" disabled={busy} onClick={() => void remove(id)}>Delete</button><button type="button" onClick={() => setConfirming(null)}>Keep</button></span>;
  return <section className={`panel integration-panel history-panel ${open ? 'is-open' : ''}`} id="history">
    <button className="integration-toggle" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="history-content"><span className="integration-icon"><History size={18} /></span><span><strong>Earlier sessions</strong><small>{saved ? saved.sessions.length ? `${count(saved.sessions.length, 'session')} saved on this computer` : 'Sessions are saved here when you close CodeWatch or switch projects' : 'Loading saved sessions'}</small></span><span className="setup-label">{open ? 'Close' : 'Show'}<ChevronRight size={14} /></span></button>
    {open && <div id="history-content" className="integration-content">
      {saved && !saved.sessions.length && <p>Nothing saved yet. A session is kept once files change, a prompt is sent, or your AI reports something.</p>}
      {saved && saved.sessions.length > 0 && <ul className="history-list">{saved.sessions.map((item) => <li key={item.runId}>
        <button type="button" className="history-open" disabled={busy} onClick={() => void run(async () => onOpen(savedState(await apiRequest(`/api/history/${item.runId}`))))}>
          <strong>{item.projectName}</strong><span>{when(item.connectedAt)} · {count(item.filesTouched, 'file')} changed{item.prompts > 0 && ` · ${count(item.prompts, 'prompt')}`}{item.testsTotal > 0 && ` · ${item.testsPassed}/${item.testsTotal} tests passed`}</span>
          {item.report && <small>{item.report}</small>}
        </button>
        {confirming === item.runId ? confirmDelete(item.runId, 'Delete this session?') : <button type="button" className="history-delete" disabled={busy} aria-label={`Delete ${item.projectName}, ${when(item.connectedAt)}`} onClick={() => setConfirming(item.runId)}><Trash2 size={13} /></button>}
      </li>)}</ul>}
      {error && <p className="inline-error" role="alert">{error}</p>}
      {saved && <div className="history-footer"><label><input type="checkbox" checked={saved.saving} disabled={busy} onChange={(event) => { const saving = event.target.checked; setSaved({ ...saved, saving }); void run(async () => { try { await apiRequest('/api/history/saving', { saving }); } finally { await load(); } }); }} />Save sessions on this computer</label>
        <span>Includes prompts, answers, commands and their output. Never file contents. The newest 50 are kept.</span>
        {saved.sessions.length > 0 && (confirming === 'all' ? confirmDelete('all', 'Delete all of them?') : <button type="button" className="button reset-button" disabled={busy} onClick={() => setConfirming('all')}>Delete all</button>)}</div>}
    </div>}
  </section>;
}

export function SavedBanner({ session, onClose, onWatch }: { session: SessionInfo; onClose: () => void; onWatch: () => void }) {
  return <section className="notice history-banner" id="overview" aria-label="Saved session">
    <History size={16} /><span><strong>{session.projectName}</strong>, saved session from {when(session.connectedAt)}. Nothing here is live.</span>
    <button type="button" className="button reset-button" onClick={onWatch}><Radio size={13} />Watch this project again</button>
    <button type="button" className="button primary-button" onClick={onClose}><ArrowLeft size={13} />Back to live</button>
  </section>;
}
