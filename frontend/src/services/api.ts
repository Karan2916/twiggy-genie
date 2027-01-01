export type EvalProfile = {
  diet: 'veg' | 'jain' | 'nonveg'
  allergens: string[]
  city: string
  budget: number
}

export type AccountProfile = {
  id: string
  name: string
  email: string
  address: string | null
  city: string | null
  diet: 'veg' | 'jain' | 'nonveg'
  allergens: string[]
  default_budget: number | null
}

export type AccountSignup = {
  name: string
  email: string
  password: string
  address: string
  diet: 'veg' | 'jain' | 'nonveg'
  allergens: string[]
  default_budget: number
}

export type CartItem = {
  id: string
  dish_id: string
  dish_name: string
  restaurant_id: string
  restaurant_name: string
  quantity: number
  unit_price: number
  line_total: number
}

export type Cart = {
  id: string
  restaurant_id: string | null
  items: CartItem[]
  total_amount: number
}

export type ChatMessage = {
  role: 'user' | 'assistant'
  content: string
}

export type ConversationHistoryMessage = {
  id: string
  role: string
  content: string
  metadata: Record<string, unknown> | null
  created_at: string
}

export type ConversationHistory = {
  conversation_id: string
  messages: ConversationHistoryMessage[]
}

export type ChatResponse = {
  conversation_id: string
  response: string
  trace?: ToolTrace[]
}

export type ToolTrace = {
  id: string
  name: string
  status: 'waiting' | 'running' | 'success' | 'error' | 'completed' | 'failed'
  summary: string
}

export type OrderPreview = {
  confirmation_id: string
  cart_id: string
  items: CartItem[]
  total_amount: number
  eta_minutes: number
  expires_at: string
  requires_additional_confirmation: boolean
}

export type OrderData = {
  id: string
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'
  total_amount: number
  city: string
  eta_minutes: number
  items: CartItem[]
}

export type OrderHistoryEntry = {
  id: string
  short_id: string
  restaurant_name: string
  items: CartItem[]
  total_amount: number
  created_at: string
  status: OrderData['status']
  eta_minutes: number | null
}

export type OrderHistory = {
  orders: OrderHistoryEntry[]
  limit: number
  has_more: boolean
}

export type WeatherFoodRecommendation = {
  dish_id: string
  dish_name: string
  restaurant_id: string
  restaurant_name: string
  cuisine: string
  price: number
  rating: number
  veg_type: string
  reason: string
}

export type WeatherRecommendations = {
  city: string
  meal_period: 'breakfast' | 'lunch' | 'dinner' | 'late_night'
  weather_available: boolean
  temperature_c: number | null
  precipitation_mm: number | null
  weather_description: string | null
  summary: string
  recommendations: WeatherFoodRecommendation[]
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(
    message: string,
    status: number,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(
  path: string,
  token: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${token}`,
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
      },
    })
  } catch {
    throw new ApiError('Could not reach Twiggy. Check your connection and try again.', 0)
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status}).`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // The API can respond with an empty body for some infrastructure failures.
    }
    throw new ApiError(detail, response.status)
  }
  return (await response.json()) as T
}

export async function createEvaluationSession(profile: EvalProfile): Promise<string> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/eval/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(profile),
    })
  } catch {
    throw new ApiError('Could not connect to Twiggy. Check that the backend is running.', 0)
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: string }
    throw new ApiError(body.detail ?? 'Could not create a session.', response.status)
  }
  const body = (await response.json()) as { token: string }
  if (!body.token) throw new ApiError('The backend returned an invalid session.', 502)
  return body.token
}

export async function signupAccount(profile: AccountSignup): Promise<string> {
  const response = await fetch(`${API_BASE}/api/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(profile),
  })
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: string }
    throw new ApiError(body.detail ?? 'Could not create account.', response.status)
  }
  const body = (await response.json()) as { token: string }
  return body.token
}

export async function loginAccount(email: string, password: string): Promise<string> {
  const response = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { detail?: string }
    throw new ApiError(body.detail ?? 'Could not log in.', response.status)
  }
  const body = (await response.json()) as { token: string }
  return body.token
}

export async function getAccountProfile(token: string): Promise<AccountProfile> {
  return request<AccountProfile>('/api/profile', token)
}

export async function getAvailableCities(): Promise<string[]> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/cities`, {
      headers: { Accept: 'application/json' },
    })
  } catch {
    throw new ApiError('Could not load available cities. Check your connection and try again.', 0)
  }
  if (!response.ok) {
    throw new ApiError(`Could not load available cities (${response.status}).`, response.status)
  }
  const cities: unknown = await response.json()
  if (!Array.isArray(cities) || !cities.every((city) => typeof city === 'string')) {
    throw new ApiError('The backend returned an invalid city list.', 502)
  }
  return cities
}

export async function updateAccountProfile(
  token: string,
  patch: Partial<Pick<AccountProfile, 'address' | 'diet' | 'allergens' | 'default_budget'>>
): Promise<AccountProfile> {
  return request<AccountProfile>('/api/profile', token, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  })
}

export async function getCart(token: string) {
  return request<Cart>('/api/cart', token)
}

export async function updateCartItem(token: string, itemId: string, quantity: number) {
  return request<Cart>(`/api/cart/items/${encodeURIComponent(itemId)}`, token, {
    method: 'PUT',
    body: JSON.stringify({ quantity }),
  })
}

export async function removeCartItem(token: string, itemId: string) {
  return request<Cart>(`/api/cart/items/${encodeURIComponent(itemId)}`, token, {
    method: 'DELETE',
  })
}

export async function getOrderHistory(
  token: string,
  filters: {
    limit?: number
    status?: OrderData['status']
    date_from?: string
    date_to?: string
  } = {},
) {
  const params = new URLSearchParams()
  if (filters.limit != null) params.set('limit', String(filters.limit))
  if (filters.status) params.set('status', filters.status)
  if (filters.date_from) params.set('date_from', filters.date_from)
  if (filters.date_to) params.set('date_to', filters.date_to)
  const search = params.toString()
  const query = search ? `?${search}` : ''
  return request<OrderHistory>(`/api/orders${query}`, token)
}

export async function getWeatherRecommendations(token: string, city?: string) {
  const query = city ? `?city=${encodeURIComponent(city)}` : ''
  return request<WeatherRecommendations>(
    `/api/recommendations/weather${query}`,
    token,
  )
}

export async function getConversationHistory(token: string, conversationId: string) {
  return request<ConversationHistory>(
    `/api/chat/${encodeURIComponent(conversationId)}/history`,
    token,
  )
}

export async function sendChatStream(
  token: string,
  message: string,
  conversationId: string | null,
  callbacks?: {
    onTextDelta?: (text: string) => void
    onEvent?: (eventName: string, data: Record<string, unknown>) => void
    voiceLanguage?: 'en'
    weatherCity?: string
  },
): Promise<ChatResponse> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/chat/stream`, {
      method: 'POST',
      headers: {
        Accept: 'text/event-stream',
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        message,
        ...(conversationId ? { conversation_id: conversationId } : {}),
        ...(callbacks?.voiceLanguage ? { voice_language: callbacks.voiceLanguage } : {}),
        ...(callbacks?.weatherCity ? { weather_city: callbacks.weatherCity } : {}),
      }),
    })
  } catch {
    throw new ApiError('Could not reach Twiggy. Check your connection and try again.', 0)
  }
  if (!response.ok) {
    let detail = `Chat request failed (${response.status}).`
    try {
      const body = (await response.json()) as { detail?: string }
      if (body.detail) detail = body.detail
    } catch {
      // Keep the safe status-based message when the response is not JSON.
    }
    throw new ApiError(detail, response.status)
  }

  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.includes('text/event-stream')) {
    return (await response.json()) as ChatResponse
  }
  if (!response.body) throw new ApiError('The chat stream was empty.', 502)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: ChatResponse | null = null
  let messageCompleteSeen = false
  let streamFailed = false
  let streamErrorMessage = ''
  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const frames = buffer.split(/\r?\n\r?\n/)
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      if (!frame.trim()) continue
      const lines = frame.split(/\r?\n/)
      if (lines.every((line) => !line || line.startsWith(':'))) continue
      let eventName = 'message'
      const data: string[] = []
      for (const line of lines) {
        if (!line || line.startsWith(':')) continue
        if (line.startsWith('event:')) eventName = line.slice(6).trim()
        if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
      }
      if (!eventName || eventName === 'ping' || eventName === 'heartbeat' || eventName === 'done') continue
      if (eventName === 'text_delta' && data.length) {
        try {
          const payload = JSON.parse(data.join('\n')) as { text?: string }
          if (!payload || typeof payload !== 'object' || typeof payload.text !== 'string') {
            throw new Error('invalid text_delta')
          }
          if (payload.text) callbacks?.onTextDelta?.(payload.text)
          callbacks?.onEvent?.(eventName, payload)
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (eventName === 'message_complete' && data.length) {
        try {
          const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
          if (
            !payload ||
            typeof payload !== 'object' ||
            typeof payload.conversation_id !== 'string' ||
            typeof payload.response !== 'string'
          ) {
            throw new Error('invalid message_complete')
          }
          if (!messageCompleteSeen) {
            result = {
              conversation_id: payload.conversation_id,
              response: payload.response,
              ...(payload.trace && Array.isArray(payload.trace) ? { trace: payload.trace as ChatResponse['trace'] } : {}),
            }
            messageCompleteSeen = true
          }
          callbacks?.onEvent?.(eventName, payload)
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (eventName === 'message' && data.length) {
        if (messageCompleteSeen) continue
        try {
          const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
          if (
            !payload ||
            typeof payload !== 'object' ||
            typeof payload.conversation_id !== 'string' ||
            typeof payload.response !== 'string'
          ) {
            throw new Error('invalid legacy message')
          }
          result = {
            conversation_id: payload.conversation_id,
            response: payload.response,
            ...(payload.trace && Array.isArray(payload.trace) ? { trace: payload.trace as ChatResponse['trace'] } : {}),
          }
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (eventName === 'tool_started' || eventName === 'tool_completed' || eventName === 'tool_failed') {
        if (!data.length) throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        try {
          const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
          if (
            !payload ||
            typeof payload !== 'object' ||
            typeof payload.tool_name !== 'string' ||
            typeof payload.tool_call_id !== 'string'
          ) {
            throw new Error(`invalid ${eventName}`)
          }
          if (eventName === 'tool_completed' && typeof payload.summary !== 'string') {
            throw new Error('invalid tool_completed')
          }
          if (eventName === 'tool_failed' && typeof payload.error !== 'string') {
            throw new Error('invalid tool_failed')
          }
          callbacks?.onEvent?.(eventName, payload)
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (eventName === 'message_start') {
        if (!data.length) throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        try {
          const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
          if (!payload || typeof payload.conversation_id !== 'string') {
            throw new Error('invalid message_start')
          }
          callbacks?.onEvent?.(eventName, payload)
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (eventName === 'stream_error') {
        if (!data.length) throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        try {
          const payload = JSON.parse(data.join('\n')) as Record<string, unknown>
          if (!payload || typeof payload.error !== 'string') {
            throw new Error('invalid stream_error')
          }
          streamFailed = true
          streamErrorMessage = payload.error as string
          callbacks?.onEvent?.(eventName, payload)
        } catch {
          throw new ApiError('Twiggy returned an invalid chat stream event.', 502)
        }
      } else if (data.length) {
        try {
          const optionalPayload = JSON.parse(data.join('\n')) as Record<string, unknown>
          callbacks?.onEvent?.(eventName, optionalPayload)
        } catch {
          // Unknown optional events do not invalidate a valid conversation.
        }
      }
    }
    if (done) break
  }
  if (streamFailed && !messageCompleteSeen) {
    throw new ApiError(streamErrorMessage || 'The chat stream failed.', 502)
  }
  if (!result) throw new ApiError('The chat stream ended without a response.', 502)
  return result
}

export function getConversationIds(key: string): string[] {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? '[]')
    return Array.isArray(value) && value.every((entry) => typeof entry === 'string')
      ? value
      : []
  } catch {
    return []
  }
}

export function addConversationId(key: string, id: string) {
  const ids = getConversationIds(key)
  sessionStorage.setItem(key, JSON.stringify([id, ...ids.filter((entry) => entry !== id)]))
}
