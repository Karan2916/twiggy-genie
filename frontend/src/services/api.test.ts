import { afterEach, describe, expect, it, vi } from 'vitest'
import { getAvailableCities, getOrderHistory, getWeatherRecommendations, sendChatStream } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('available cities API', () => {
  it('loads the public restaurant city list without requiring a session token', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify(['Bengaluru', 'Mumbai']),
      { headers: { 'Content-Type': 'application/json' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await expect(getAvailableCities()).resolves.toEqual(['Bengaluru', 'Mumbai'])
    expect(fetchMock).toHaveBeenCalledWith('/api/cities', {
      headers: { Accept: 'application/json' },
    })
  })
})

describe('order history API', () => {
  it('passes filters and bearer authentication to the owner-scoped endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ orders: [], limit: 5, has_more: false }),
      { headers: { 'Content-Type': 'application/json' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await expect(getOrderHistory('private-token', {
      limit: 5,
      status: 'CANCELLED',
      date_from: '2026-12-01',
      date_to: '2026-12-27',
    })).resolves.toEqual({ orders: [], limit: 5, has_more: false })
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/orders?limit=5&status=CANCELLED&date_from=2026-12-01&date_to=2026-12-27',
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer private-token',
        }),
      }),
    )
  })
})

describe('weather recommendations API', () => {
  it('uses the profile city by default and sends bearer authentication', async () => {
    const responseBody = {
      city: 'Bengaluru',
      meal_period: 'lunch',
      weather_available: false,
      temperature_c: null,
      precipitation_mm: null,
      weather_description: null,
      summary: 'Weather is temporarily unavailable.',
      recommendations: [],
    }
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify(responseBody),
      { headers: { 'Content-Type': 'application/json' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await expect(getWeatherRecommendations('private-token')).resolves.toEqual(responseBody)
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/recommendations/weather',
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: 'Bearer private-token' }),
      }),
    )
  })

  it('encodes a manually selected city', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify({
        city: 'New City',
        meal_period: 'dinner',
        weather_available: false,
        temperature_c: null,
        precipitation_mm: null,
        weather_description: null,
        summary: 'Fallback picks.',
        recommendations: [],
      }),
      { headers: { 'Content-Type': 'application/json' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await getWeatherRecommendations('private-token', 'New City')

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/recommendations/weather?city=New%20City',
      expect.any(Object),
    )
  })
})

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

  it('forwards incremental text and tool events', async () => {
    const chunks: string[] = []
    const events: string[] = []
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      [
        'event: text_delta',
        'data: {"text":"Hello "}',
        '',
        'event: tool_started',
        'data: {"tool_name":"view_cart","tool_call_id":"call-1","status":"running"}',
        '',
        'event: tool_completed',
        'data: {"tool_name":"view_cart","tool_call_id":"call-1","status":"completed","summary":"Completed"}',
        '',
        'event: text_delta',
        'data: {"text":"world"}',
        '',
        'event: message_complete',
        'data: {"conversation_id":"conversation-1","response":"Hello world"}',
        '',
        'event: done',
        'data: [DONE]',
        '',
      ].join('\n'),
      { headers: { 'Content-Type': 'text/event-stream' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await sendChatStream('private-token', 'hello', null, {
      weatherCity: 'Mumbai',
      onTextDelta: (text) => chunks.push(text),
      onEvent: (eventName) => events.push(eventName),
    })

    expect(chunks.join('')).toBe('Hello world')
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/chat/stream',
      expect.objectContaining({
        body: JSON.stringify({ message: 'hello', weather_city: 'Mumbai' }),
      }),
    )
    expect(events).toEqual(expect.arrayContaining([
      'tool_started',
      'tool_completed',
      'message_complete',
    ]))
  })

  it('ignores unknown optional events and legacy message after message_complete', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      [
        ': heartbeat',
        '',
        'event: optional_event',
        'data: {"notice":"safe"}',
        '',
        'event: message_complete',
        'data: {"conversation_id":"conversation-1","response":"Final once"}',
        '',
        'event: message',
        'data: {"conversation_id":"conversation-1","response":"Final once"}',
        '',
        'event: done',
        'data: [DONE]',
        '',
      ].join('\n'),
      { headers: { 'Content-Type': 'text/event-stream' } },
    ))
    vi.stubGlobal('fetch', fetchMock)

    await expect(sendChatStream('private-token', 'hello', null)).resolves.toEqual({
      conversation_id: 'conversation-1',
      response: 'Final once',
    })
  })

  it('rejects malformed critical text_delta JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
      'event: text_delta\ndata: {malformed\n\n',
      { headers: { 'Content-Type': 'text/event-stream' } },
    )))

    await expect(sendChatStream('private-token', 'hello', null)).rejects.toThrow(
      'Twiggy returned an invalid chat stream event.',
    )
  })

  it('preserves stream_error as a useful failure', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
      'event: stream_error\ndata: {"error":"Please retry."}\n\n',
      { headers: { 'Content-Type': 'text/event-stream' } },
    )))

    await expect(sendChatStream('private-token', 'hello', null)).rejects.toThrow('Please retry.')
  })
})
