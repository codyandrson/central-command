/**
 * A send the gateway REFUSES (it answered ok:false: an attachment it cannot
 * deliver, a blocked composer) happens before any turn exists, so the cockpit
 * must not show it as sent: no message row, no empty System row, no spinner,
 * and the error reaches the composer, which restores the draft. A send whose
 * outcome is unknown (timeout, dropped socket) keeps its failed bubble.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, act, waitFor } from '@testing-library/react';
import { useEffect } from 'react';
import type { ChatMsg } from '@/features/chat/types';
import type { RpcResponseError as RpcResponseErrorType } from '@/hooks/useWebSocket';

const REFUSAL =
  "'tile.png' is an image and cannot be delivered: the model this session runs on (cc-default) cannot read images.";

describe('ChatContext.handleSend refusals', () => {
  beforeEach(() => {
    vi.resetModules();
    vi.clearAllMocks();
  });

  async function setup(sendError: (RpcErr: typeof RpcResponseErrorType) => Error) {
    const { RpcResponseError } = await import('@/hooks/useWebSocket');
    const rpcMock = vi.fn(async (method: string) => {
      if (method === 'chat.send') throw sendError(RpcResponseError);
      return {};
    });
    vi.doMock('./GatewayContext', () => ({
      useGateway: () => ({ connectionState: 'disconnected', rpc: rpcMock, subscribe: vi.fn(() => () => {}) }),
    }));
    vi.doMock('./SessionContext', () => ({
      useSessionContext: () => ({ currentSession: 'main', sessions: [] }),
    }));
    vi.doMock('./SettingsContext', () => ({
      useSettings: () => ({ soundEnabled: false, speak: vi.fn() }),
    }));
    const { ChatProvider, useChat } = await import('./ChatContext');

    let chat: ReturnType<typeof useChat> | null = null;
    function Consumer() {
      const c = useChat();
      useEffect(() => {
        chat = c;
      }, [c]);
      return null;
    }
    render(
      <ChatProvider>
        <Consumer />
      </ChatProvider>,
    );
    await waitFor(() => expect(chat).not.toBeNull());
    return { current: () => chat! };
  }

  it('takes a refused send back and rethrows the API reason for the composer', async () => {
    const chat = await setup((RpcErr) => new RpcErr(REFUSAL));

    let thrown: unknown = null;
    await act(async () => {
      try {
        await chat.current().handleSend('look at this', [
          { id: '1', mimeType: 'image/webp', content: 'b64', preview: '', name: 'tile.png' },
        ]);
      } catch (e) {
        thrown = e;
      }
    });

    expect((thrown as Error | null)?.message).toBe(REFUSAL);
    const rows: ChatMsg[] = chat.current().messages;
    expect(rows.filter((m) => m.role === 'user')).toHaveLength(0);
    expect(rows.filter((m) => m.role === 'system')).toHaveLength(0);
    expect(chat.current().isGenerating).toBe(false);
  });

  it('keeps a failed bubble WITH its text when the outcome is unknown (timeout)', async () => {
    const chat = await setup(() => new Error('Timeout'));

    await act(async () => {
      await chat.current().handleSend('hello');
    });

    const rows: ChatMsg[] = chat.current().messages;
    const user = rows.find((m) => m.role === 'user');
    expect(user?.failed).toBe(true);
    const system = rows.find((m) => m.role === 'system');
    expect(system?.rawText).toBe('Send error: Timeout');
    expect(chat.current().isGenerating).toBe(false);
  });
});
