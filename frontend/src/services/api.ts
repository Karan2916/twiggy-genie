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
  status: 'success' | 'error'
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
  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const frames = buffer.split(/\r?\n\r?\n/)
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      let eventName = 'message'
      const data: string[] = []
      for (const line of frame.split(/\r?\n/)) {
        if (line.startsWith('event:')) eventName = line.slice(6).trim()
        if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
      }
      if (eventName === 'message' && data.length) {
        try {
          result = JSON.parse(data.join('\n')) as ChatResponse
        } catch {
          throw new ApiError('Twiggy returned an invalid chat response.', 502)
        }
      }
    }
    if (done) break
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
