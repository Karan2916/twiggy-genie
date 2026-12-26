import { afterEach, describe, expect, it, vi } from 'vitest'
import { sendChatStream } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('chat SSE client', () => {
  it('parses the backend completed-turn event and forwards bearer auth', async () => {
    const payload = {
      conversation_id: 'conversation-1',
      response: 'Found three vegetarian restaurants.',
    }
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      `event: message\ndata: ${JSON.stringify(payload)}\n\nevent: done\ndata: [DONE]\n\n`,
      { headers: { 'Content-Type': 'text/event-stream' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await expect(sendChatStream('private-token', 'find vegetarian food', null)).resolves.toEqual(payload)
    expect(fetchMock).toHaveBeenCalledWith('/api/chat/stream', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer private-token' }),
      body: JSON.stringify({ message: 'find vegetarian food' }),
    }))
  })
})
