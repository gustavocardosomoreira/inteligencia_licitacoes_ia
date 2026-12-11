// @vitest-environment jsdom
import React from 'react';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { resolve, delimiter } from 'node:path';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { useAssistantTool } from '@assistant-ui/react';
import { useAgUiInterrupts, useAgUiSubmitInterruptResponses } from '@assistant-ui/react-ag-ui';
import { z } from 'zod';
import navigationParameters from './interfaceNavegar.schema.json';
import { MaestroWorkspaceRuntimes } from '../components/MaestroWorkspaceRuntimes';
import ChatComposer from '../components/ChatComposer';
import { MaestroCheckpointDialog } from '../components/MaestroCheckpointDialog';
import { useWorkspaceStore } from '../store/workspaceStore';

// Real TCP/HTTP/SSE. Observe requests and bytes via Response.clone, never synthesize events.
const networkFetch = globalThis.fetch;
const initial = useWorkspaceStore.getState();
let processHandle, origin, logs = '', requests, adapters;
const catalog = (ws, id) => ({ currentWorkspace: { id: ws }, activeThreadId: id,
  threads: [{ id, activity: [], turns: [] }], conversationsLoadedForWorkspace: null, showThinking: false });
const base = (ws, id) => `${origin}/api/workspace/${ws}/conversations/${id}/agui`;
const api = async (path, options) => {
  const r = await networkFetch(origin + path, options);
  expect(r.ok, `${r.status}: ${path}`).toBe(true);
  return r.json();
};
const until = (fn) => waitFor(fn, { timeout: 25000 });
const texts = (a) => a.runtime.thread.getState().messages.flatMap(m => m.content.filter(p => p.type === 'text').map(p => p.text));
const runs = () => requests.filter(r => r.url.endsWith('/agui/run'));
const lastUser = r => r.body.messages.filter(m => m.role === 'user').at(-1)?.content;
const current = (ws = 'ws') => adapters.get(ws);
const send = async (content, ws) => { await act(async () => { expect(await current(ws).onNewMessage(content)).toBe(true); }); };
const ready = (ws) => until(() => expect(current(ws)?.runtime.thread.getState().isSendDisabled).toBe(false));
const complete = (index) => until(() => expect(runs()[index]?.events.at(-1)?.type, JSON.stringify(runs()[index]?.events)).toBe('RUN_FINISHED'));
const tool = { toolName: 'client_lookup', type: 'human', description: 'Fixture lookup', parameters: z.object({}) };

function ToolRegistration() { useAssistantTool(tool); return null; }
function NativeControls({ adapter, registerTool }) {
  const interrupts = useAgUiInterrupts();
  const submit = useAgUiSubmitInterruptResponses();
  return <>
    <ChatComposer handleSendMessage={adapter.onNewMessage} isRunning={adapter.isRunning} />
    {registerTool && <ToolRegistration />}
    <MaestroCheckpointDialog isOpen={interrupts.length > 0}
      checkpointData={{ checkpoint_id: interrupts.map(i => i.id).join(':'), interrupts }}
      onClose={() => {}} onAction={submit} />
  </>;
}
function mount(ws = 'ws', registerTool = false) {
  const renderTree = id => <MaestroWorkspaceRuntimes workspaceId={id} apiBase={`${origin}/api`}>
    {(a, scope) => { adapters.set(scope, a); return <NativeControls adapter={a} registerTool={registerTool} />; }}
  </MaestroWorkspaceRuntimes>;
  const view = render(renderTree(ws));
  return { ...view, navigate(id, conversation) { act(() => { useWorkspaceStore.setState(catalog(id, conversation)); view.rerender(renderTree(id)); }); } };
}

beforeAll(async () => {
  const backend = resolve('../backend');
  processHandle = spawn(process.env.PARITY_PYTHON || 'python', ['-u', 'tests/maestro_agui_composed_server.py'], {
    cwd: backend, env: { ...process.env, PYTHONPATH: [backend, process.env.PYTHONPATH].filter(Boolean).join(delimiter) },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  processHandle.stdout.on('data', b => { logs += b.toString(); const port = logs.match(/PARITY_PORT=(\d+)/)?.[1]; if (port) origin = `http://127.0.0.1:${port}`; });
  processHandle.stderr.on('data', b => { logs += b.toString(); });
  await waitFor(async () => { expect(origin, logs).toBeTruthy(); expect((await networkFetch(`${origin}/fixture/state`)).ok).toBe(true); }, { timeout: 90000, interval: 200 });
}, 100000);
afterAll(async () => {
  if (!processHandle || processHandle.exitCode !== null) return;
  const exited = once(processHandle, 'exit');
  if (origin) await networkFetch(`${origin}/fixture/shutdown`, { method: 'POST' }).catch(() => {});
  const timer = setTimeout(() => processHandle.kill(), 15000);
  try { await exited; } finally { clearTimeout(timer); }
}, 20000);
beforeEach(() => {
  requests = []; adapters = new Map();
  useWorkspaceStore.setState({ ...initial, ...catalog('ws', 'a') }, true);
  vi.stubGlobal('fetch', async (url, options) => {
    const r = { url: String(url), method: options?.method || 'GET', body: options?.body ? JSON.parse(options.body) : null, events: [] };
    requests.push(r);
    const response = await networkFetch(url, options);
    r.status = response.status;
    if (r.url.endsWith('/agui/run') && response.ok) {
      const reader = response.clone().body.getReader();
      void (async () => {
        let buffer = ''; const decoder = new TextDecoder();
        try { for (;;) { const { done, value } = await reader.read(); if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n'); buffer = lines.pop();
          for (const line of lines) if (line.startsWith('data: ')) r.events.push(JSON.parse(line.slice(6)));
        } } catch { /* native cancellation can close the observed stream */ }
      })();
    }
    return response;
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useWorkspaceStore.setState(initial, true); });

it('stream, switch, native queue, references and completed cold history', async () => {
  const view = mount(); await ready();
  await send('hold-a');
  await until(() => expect(texts(current())).toContain('partial-hold-a'));
  const ids = [4]; await send({ text: 'queued-ref', candidateIds: ids }); ids.push(8);
  await until(() => expect(current().runtime.thread.composer.getState().queue).toHaveLength(1));
  expect(runs()).toHaveLength(1);
  await act(async () => current().runtime.threads.switchToThread('b')); await ready();
  await send('only-b'); await until(() => expect(texts(current())).toContain('reply:only-b'));
  await complete(1); expect(texts(current())).not.toContain('partial-hold-a');
  view.navigate('other', 'z'); await ready('other'); await send('only-z', 'other');
  await until(() => expect(texts(current('other'))).toContain('reply:only-z'));
  expect(texts(current('other'))).not.toContain('only-b'); await complete(2);
  view.navigate('ws', 'a'); await ready();
  await until(() => expect(texts(current())).toContain('partial-hold-a'));
  await api('/fixture/release/hold-a', { method: 'POST' });
  await until(() => expect(runs()).toHaveLength(4));
  expect(runs()[3].body.forwardedProps.runConfig).toMatchObject({ candidate_ids: [4], workspace_id: 'ws', conversation_id: 'a' });
  await complete(3); await until(() => expect(texts(current())).toContain('reply:queued-ref'));
  view.unmount(); adapters.clear(); useWorkspaceStore.setState(catalog('ws', 'a'));
  mount(); await ready(); await until(() => expect(texts(current())).toContain('reply:queued-ref'));
  expect(texts(current())).toContain('partial-hold-a-done');
  expect(texts(current())).not.toContain('only-b'); expect(texts(current())).not.toContain('immediate-new');
  expect((await networkFetch(base('other', 'a') + '/history')).status).toBe(404);
  expect(runs()).toHaveLength(4);
}, 120000);

it('explicit cancellation, parked HITL cancellation and native FIFO restart', async () => {
  useWorkspaceStore.setState(catalog('ws', 'cancel'));
  mount(); await ready(); await send('hold-cancel');
  await until(() => expect(texts(current())).toContain('partial-hold-cancel'));
  await send('queued-after-cancel');
  await until(() => expect(current().runtime.thread.composer.getState().queue).toHaveLength(1));
  await act(async () => current().cancelTurn());
  expect(requests.find(r => r.url.endsWith('/cancel'))?.status).toBe(200);
  expect(runs()).toHaveLength(1);
  await send('trigger-queue'); await until(() => expect(runs()).toHaveLength(3));
  expect(runs().slice(1).map(lastUser)).toEqual(['queued-after-cancel', 'trigger-queue']);
  await complete(2); await until(() => expect(current().runtime.thread.getState().isRunning).toBe(false));
  await send('question-park'); await complete(3);
  expect(runs()[3].events.at(-1).outcome.interrupts[0].reason).toBe('ask_question');
  await until(() => expect(screen.getByRole('dialog')).toBeTruthy());
  await act(async () => current().cancelTurn());
  const cancels = requests.filter(r => r.url.endsWith('/cancel'));
  for (const index of [0, 3]) expect(cancels).toEqual(expect.arrayContaining([expect.objectContaining({ url: base('ws', 'cancel') + '/runs/' + runs()[index].body.runId + '/cancel', status: 200 })]));
  await until(() => expect(screen.queryByRole('dialog')).toBeNull());
  await send('after-park-cancel'); await until(() => expect(runs()).toHaveLength(5)); await complete(4);
}, 120000);

it('native question resume', async () => {
  useWorkspaceStore.setState(catalog('ws', 'hitl'));
  mount('ws', true); await ready(); await send('question-resolve'); await complete(0);
  await until(() => expect(screen.getByRole('dialog')).toBeTruthy());
  fireEvent.click(screen.getByRole('radio', { name: 'Beta' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirmar Decisão' }));
  await until(() => expect(runs()).toHaveLength(2)); expect(runs()[1].body.resume).toHaveLength(1);
  expect(lastUser(runs()[1])).toBe('question-resolve'); await complete(1);
  await until(() => expect(current().runtime.thread.getState().isRunning).toBe(false));
}, 120000);

it('frontend tool result resumes the native turn and preserves the public transcript', async () => {
  useWorkspaceStore.setState(catalog('ws', 'tool'));
  mount('ws', true); await ready();
  await send('client-tool'); await until(() => expect(runs()).toHaveLength(1));
  expect(runs()[0].body.tools).toEqual(expect.arrayContaining([
    expect.objectContaining({ name: 'client_lookup', parameters: expect.objectContaining({ type: 'object' }) }),
    expect.objectContaining({ name: 'interface_navegar', parameters: navigationParameters }),
  ]));
  await complete(0);
  const state = await api('/fixture/state');
  expect(state.calls.find(c => c.prompt === 'client-tool')?.tools).toContain('client_lookup');
  const call = runs()[0].events.find(e => e.type === 'TOOL_CALL_START' && e.toolCallName === 'client_lookup'); expect(call).toBeTruthy();
  const thread = current().runtime.thread;
  const message = () => thread.getState().messages.find(m => m.content.some(p => p.toolCallId === call.toolCallId));
  await until(() => expect(message()).toBeDefined());
  await act(async () => thread.getMessageById(message().id).getMessagePartByToolCallId(call.toolCallId).addToolResult({ found: true }));
  await until(() => expect(runs()).toHaveLength(2)); expect(runs()[1].body.resume ?? []).toEqual([]);
  expect(runs()[1].body.messages).toEqual(expect.arrayContaining([expect.objectContaining({ role: 'tool', toolCallId: call.toolCallId })]));
  await complete(1);
  const completed = await api('/fixture/state');
  const continuation = completed.calls.filter(c => c.prompt === 'client-tool').at(-1);
  expect(continuation.tool_results).toEqual(expect.arrayContaining([expect.stringMatching(/found.*true/i)]));
  // Cold history currently restores AGY's public transcript only. The live wire
  // tool identity is temporary; restoring tool cards is deferred to upstream.
  await until(async () => {
    const history = await (await networkFetch(base('ws', 'tool') + '/history')).json();
    expect(history.messages.filter(m => m.role === 'user').map(m => m.content)).toEqual(['client-tool']);
    expect(history.messages.filter(m => m.role === 'assistant').map(m => m.content)).toEqual(['reply:client-tool']);
    expect(history.messages.filter(m => m.role === 'tool')).toEqual([]);
  });
}, 120000);

it('immediate send after new conversation', async () => {
  useWorkspaceStore.setState(catalog('ws', 'new-source'));
  mount(); await ready();
  const catalogPath = '/api/workspace/ws/conversations';
  const before = (await api(catalogPath)).map(c => c.id);
  const creates = () => requests.filter(r => r.url === origin + catalogPath && r.method === 'POST');
  expect(current().runtime.threads.mainItem.getState().remoteId).toBe('new-source');
  // Report any spurious mount-time creation without skipping the immediate-send checks.
  const createsBeforeIntent = creates().length;
  expect.soft(creates()).toHaveLength(0);
  let sending; act(() => { current().prepareNewThread(); sending = current().onNewMessage('immediate-new'); });
  await act(async () => expect(await sending, useWorkspaceStore.getState().error).toBe(true));
  await until(() => expect(runs()).toHaveLength(1));
  await complete(0);
  expect.soft(creates().slice(createsBeforeIntent).map(r => r.status)).toEqual([201]);
  const after = (await api(catalogPath)).map(c => c.id);
  const created = after.filter(id => !before.includes(id));
  const newId = runs()[0].body.threadId;
  expect.soft(created).toEqual([newId]);
  expect.soft(after).toHaveLength(before.length + 1);
  expect(newId).not.toBe('new-source');
  expect(runs()[0].url).toBe(base('ws', newId) + '/run');
  expect(runs()[0].body.forwardedProps.runConfig.conversation_id).toBe(newId);
  await until(() => {
    expect(current().runtime.threads.mainItem.getState().remoteId).toBe(newId);
    expect(useWorkspaceStore.getState().activeThreadId).toBe(newId);
    expect(texts(current())).toContain('reply:immediate-new');
  });
  expect.soft(creates()).toHaveLength(1);
  expect(runs()).toHaveLength(1);
}, 120000);

it('raw production SSE: delivers completed assistant text without normalization', async () => {
  useWorkspaceStore.setState(catalog('ws', 'raw'));
  mount(); await ready(); await send('raw-probe'); await complete(0);
  await until(() => expect(texts(current()), useWorkspaceStore.getState().error).toContain('reply:raw-probe'));
}, 120000);

it('real child step attribution on wire and native assistant output', async () => {
  useWorkspaceStore.setState(catalog('ws', 'child'));
  mount(); await ready(); await send('child-case'); await complete(0);
  const events = runs()[0].events;
  const start = events.find(e => e.type === 'SUBAGENT_STARTED');
  expect(start).toBeDefined();
  expect(events).toEqual(expect.arrayContaining([
    expect.objectContaining({ type: 'SUBAGENT_FINISHED', subagentRunId: start.subagentRunId }),
  ]));
  await until(() => expect(texts(current()).join(' ')).toContain('child-evidence-result'));
  // Native AG-UI subagent events are now the wire contract consumed by
  // assistant-ui/react-ag-ui for nested child messages.
}, 120000);
