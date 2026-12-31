import { describe, expect, it } from 'vitest';
import { savedState } from '../components/HistoryPanel';

const event = (sequence: number, type: string, data: object) => ({ schemaVersion: 1, runId: 'watch_1', eventId: `e${sequence}`, timestamp: `2026-01-01T10:00:0${sequence}+00:00`, sequence, status: 'completed', source: 'agent', type, data });
const frame = (watching: boolean) => ({
  kind: 'snapshot',
  session: { runId: 'watch_1', projectPath: 'D:\\shop', projectName: 'shop', agentName: 'Codex', watching, connectedAt: '2026-01-01T10:00:00+00:00', lastActivityAt: '2026-01-01T10:05:00+00:00', eventCount: 2, trackedFiles: 1, warnings: [], filesTouched: 0 },
  events: [event(2, 'test_passed', { message: 'ok', name: 'cart', nodeId: 'tests', attempt: 1 })],
  retainedEvents: [event(1, 'agent_message', { message: 'Started' })],
  graph: { nodes: [], edges: [] },
  prompts: { items: [], listening: false, agentName: null },
});

describe('savedState', () => {
  it('shows a saved session as finished, even one a crash left marked as watching', () => {
    const state = savedState(frame(true));
    expect(state.session?.watching).toBe(false);
    expect(state.tests.cart.status).toBe('passed');
    expect(state.agentReport?.data.message).toBe('Started');
    expect(state.finishedAt! - state.startedAt!).toBe(5 * 60_000);
  });
  it('refuses anything that is not a saved session', () => {
    expect(() => savedState({ kind: 'heartbeat' })).toThrow('could not be read');
    expect(() => savedState({ ...frame(false), session: null })).toThrow('could not be read');
    expect(() => savedState({ detail: 'broken' })).toThrow();
  });
});
