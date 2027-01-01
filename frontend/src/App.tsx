import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import {
  ArrowDown,
  ArrowUp,
  Check,
  CircleHelp,
  Clock3,
  Copy,
  History,
  Leaf,
  LogOut,
  MessageSquarePlus,
  MoreHorizontal,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  UserRound,
  Utensils,
  X,
} from 'lucide-react'
import {
  ApiError,
  createEvaluationSession,
  getAccountProfile,
  getAvailableCities,
  getCart,
  getConversationHistory,
  getConversationIds,
  getOrderHistory,
  getWeatherRecommendations,
  removeCartItem,
  sendChatStream,
  updateCartItem,
  updateAccountProfile,
  loginAccount,
  signupAccount,
  type AccountProfile,
  type Cart,
  type ChatMessage,
  type ConversationHistoryMessage,
  type EvalProfile,
  type OrderData,
  type OrderHistoryEntry,
  type OrderPreview,
  type ToolTrace,
  type WeatherRecommendations,
} from './services/api'
import VoiceControl from './components/VoiceControl'
import { useVoiceAssistant } from './hooks/useVoiceAssistant'
import type { VoiceLanguageCode } from './services/speechRecognition'
import './App.css'

type UserSession = {
  token: string
  profile: EvalProfile | null
}

type VisibleMessage = ChatMessage & {
  id: string
  traces?: ToolTrace[]
  preview?: OrderPreview
  order?: OrderData
}

const SESSION_KEY = 'twiggy.session'
const CONVERSATIONS_KEY = 'twiggy.conversations'

const suggestions = [
  { icon: Leaf, text: 'Find vegetarian food near me', tone: 'mint' },
  { icon: Utensils, text: 'Show me good dosa places in Bengaluru', tone: 'peach' },
  { icon: ShoppingBag, text: 'What’s in my cart?', tone: 'lavender' },
]

function readSession(): UserSession | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as UserSession) : null
  } catch {
    return null
  }
}

function getUserName(profile: EvalProfile | null) {
  return profile?.city ? `Diner in ${profile.city}` : 'Welcome back'
}

function extractAgentArtifacts(
  history: ConversationHistoryMessage[],
): VisibleMessage[] {
  const visible: VisibleMessage[] = []
  let pendingTraces: ToolTrace[] = []
  let pendingPreview: OrderPreview | undefined
  let pendingOrder: OrderData | undefined
  let traceIndex = 0

  for (const entry of history) {
    if (entry.role === 'tool') {
      const toolName = entry.metadata?.name
      const payload = parseToolContent(entry.content)
      if (typeof toolName === 'string') {
        const result = isRecord(payload) ? payload : {}
        if (
          toolName === 'add_to_cart' ||
          toolName === 'remove_from_cart' ||
          toolName === 'place_order'
        ) {
          for (const message of visible) message.preview = undefined
          pendingPreview = undefined
        }
        pendingTraces.push({
          id: `${entry.id}-${traceIndex++}`,
          name: toolName,
          status: result.error ? 'error' : 'success',
          summary: toolSummary(toolName, payload),
        })
        if (toolName === 'preview_order' && !result.error) {
          pendingPreview = parseOrderPreview(payload)
        }
        if (
          (toolName === 'place_order' || toolName === 'track_order') &&
          !result.error
        ) {
          pendingOrder = parseOrderData(payload)
        }
      }
      continue
    }

    if (entry.role === 'assistant' && entry.metadata?.tool_calls) {
      continue
    }
    if (entry.role !== 'user' && entry.role !== 'assistant') continue
    if (!entry.content.trim()) continue

    visible.push({
      id: entry.id,
      role: entry.role,
      content: entry.content,
      traces: entry.role === 'assistant' ? pendingTraces : undefined,
      preview: entry.role === 'assistant' ? pendingPreview : undefined,
      order: entry.role === 'assistant' ? pendingOrder : undefined,
    })
    if (entry.role === 'assistant') {
      pendingTraces = []
      pendingPreview = undefined
      pendingOrder = undefined
    }
  }
  return visible
}

function parseToolContent(content: string): unknown {
  try {
    const parsed: unknown = JSON.parse(content)
    if (typeof parsed === 'string') return parseToolContent(parsed)
    if (isRecord(parsed)) {
      const record = parsed
      if (record.result && typeof record.result === 'object') {
        return record.result
      }
      return record
    }
    if (Array.isArray(parsed)) return parsed
  } catch {
    return { detail: content }
  }
  return {}
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isCartItem(value: unknown): value is Cart['items'][number] {
  if (!isRecord(value)) return false
  return ['id', 'dish_id', 'dish_name', 'restaurant_id', 'restaurant_name'].every(
    (key) => typeof value[key] === 'string',
  ) && ['quantity', 'unit_price', 'line_total'].every(
    (key) => typeof value[key] === 'number',
  )
}

function parseOrderPreview(payload: unknown): OrderPreview | undefined {
  if (!isRecord(payload) || !Array.isArray(payload.items) || !payload.items.every(isCartItem)) {
    return undefined
  }
  if (
    typeof payload.confirmation_id !== 'string' ||
    typeof payload.cart_id !== 'string' ||
    typeof payload.total_amount !== 'number' ||
    typeof payload.eta_minutes !== 'number' ||
    typeof payload.expires_at !== 'string' ||
    !Number.isFinite(Date.parse(payload.expires_at)) ||
    typeof payload.requires_additional_confirmation !== 'boolean'
  ) return undefined
  return {
    confirmation_id: payload.confirmation_id,
    cart_id: payload.cart_id,
    items: payload.items,
    total_amount: payload.total_amount,
    eta_minutes: payload.eta_minutes,
    expires_at: payload.expires_at,
    requires_additional_confirmation: payload.requires_additional_confirmation,
  }
}

function parseOrderData(payload: unknown): OrderData | undefined {
  const statuses: OrderData['status'][] = [
    'PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED',
  ]
  if (!isRecord(payload) || !Array.isArray(payload.items) || !payload.items.every(isCartItem)) {
    return undefined
  }
  const status = typeof payload.status === 'string'
    ? statuses.find((candidate) => candidate === payload.status)
    : undefined
  if (
    typeof payload.id !== 'string' ||
    !status ||
    typeof payload.total_amount !== 'number' ||
    typeof payload.city !== 'string' ||
    typeof payload.eta_minutes !== 'number'
  ) return undefined
  return {
    id: payload.id,
    status,
    total_amount: payload.total_amount,
    city: payload.city,
    eta_minutes: payload.eta_minutes,
    items: payload.items,
  }
}

function toolSummary(toolName: string, payload: unknown) {
  const record = isRecord(payload) ? payload : {}
  if (record.error) return String(record.error)
  if (toolName === 'search_restaurants' && Array.isArray(payload)) {
    return `Found ${payload.length} restaurant${payload.length === 1 ? '' : 's'}`
  }
  if (toolName === 'get_menu' && Array.isArray(payload)) {
    return `Loaded ${payload.length} menu items`
  }
  if (toolName === 'view_cart' && typeof record.total_amount === 'number') {
    return `Cart total ₹${record.total_amount}`
  }
  if (toolName === 'remove_from_cart' && Array.isArray(record.items)) {
    return `Cart updated · ${record.items.length} item types`
  }
  if (toolName === 'get_order_history' && Array.isArray(record.orders)) {
    return `Found ${record.orders.length} orders`
  }
  if (toolName === 'preview_order' && typeof record.total_amount === 'number') {
    return `Preview total ₹${record.total_amount}`
  }
  if (toolName === 'place_order') return 'Order placed'
  if (toolName === 'track_order') return `Status ${String(record.status ?? '')}`
  if (toolName === 'cancel_order') return 'Cancellation request processed'
  return 'Completed'
}

function getPendingPreview(messages: VisibleMessage[]) {
  const preview = [...messages].reverse().find((message) => message.preview)?.preview
  const expiresAt = preview ? Date.parse(preview.expires_at) : Number.NaN
  if (!preview || !Number.isFinite(expiresAt) || expiresAt <= Date.now()) return undefined
  return preview
}

function AuthScreen({
  onSession,
  notice,
  availableCities,
  citiesLoading,
  citiesError,
}: {
  onSession: (session: UserSession) => void
  notice: string
  availableCities: string[]
  citiesLoading: boolean
  citiesError: string
}) {
  const [mode, setMode] = useState<'signup' | 'login' | 'evaluation' | 'existing'>('evaluation')
  const [diet, setDiet] = useState<EvalProfile['diet']>('veg')
  const [allergens, setAllergens] = useState('')
  const [city, setCity] = useState('')
  const selectedCity = availableCities.includes(city)
    ? city
    : availableCities.includes('Bengaluru')
      ? 'Bengaluru'
      : availableCities[0] ?? ''
  const [budget, setBudget] = useState('500')
  const [token, setToken] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [address, setAddress] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (mode === 'existing') {
        if (!token.trim()) throw new Error('Enter your bearer token to continue.')
        await getCart(token.trim())
        const session = { token: token.trim(), profile: null }
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
        onSession(session)
        return
      }
      if (mode === 'signup') {
        if (!availableCities.includes(address)) {
          throw new Error('Choose a delivery city where Twiggy has restaurants.')
        }
        const bearerToken = await signupAccount({
          name: name.trim(),
          email: email.trim(),
          password,
          address: address.trim(),
          diet,
          allergens: allergens.split(',').map((item) => item.trim()).filter(Boolean),
          default_budget: Number(budget),
        })
        const session = { token: bearerToken, profile: { diet, allergens: allergens.split(',').map((item) => item.trim()).filter(Boolean), city: address, budget: Number(budget) } }
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
        onSession(session)
        return
      }
      if (mode === 'login') {
        const bearerToken = await loginAccount(email.trim(), password)
        const session = { token: bearerToken, profile: null }
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
        onSession(session)
        return
      }
      if (!availableCities.includes(selectedCity)) {
        throw new Error('Choose a city where Twiggy has restaurants.')
      }
      const profile: EvalProfile = {
        diet,
        allergens: allergens
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
        city: selectedCity,
        budget: Number(budget),
      }
      const bearerToken = await createEvaluationSession(profile)
      const session = { token: bearerToken, profile }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
      onSession(session)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not start a session.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-shell">
      <div className="auth-art" aria-hidden="true">
        <div className="auth-orbit orbit-one" />
        <div className="auth-orbit orbit-two" />
        <div className="auth-food">🥑</div>
        <div className="auth-leaf leaf-one">✦</div>
        <div className="auth-leaf leaf-two">✳</div>
        <div className="auth-art-copy">
          <span className="eyebrow light">A little more joy in every bite</span>
          <h1>Good food.<br />Good mood.</h1>
          <p>Your cravings, translated into something delicious.</p>
        </div>
      </div>
      <section className="auth-panel">
        <Brand />
        <div className="auth-form-wrap">
          <span className="eyebrow">YOUR FOOD, YOUR WAY</span>
          <h2>{mode === 'signup' ? 'Create your account' : mode === 'login' ? 'Welcome back' : mode === 'evaluation' ? 'Let’s get you started' : 'Welcome back'}</h2>
          <p className="muted">
            {mode === 'signup'
              ? 'Create an account with your delivery and food preferences.'
              : mode === 'login'
                ? 'Log in with your account email and password.'
                : mode === 'evaluation'
                  ? 'Set your preferences for a fresh Twiggy evaluation session.'
                  : 'Continue with a bearer token from your Twiggy session.'}
          </p>
          <div className="auth-tabs" role="tablist" aria-label="Session options">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'signup'}
              className={mode === 'signup' ? 'active' : ''}
              onClick={() => setMode('signup')}
            >
              Sign up
            </button>
            <button type="button" role="tab" aria-selected={mode === 'login'} className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>
              Log in
            </button>
            <button type="button" role="tab" aria-selected={mode === 'evaluation'} className={mode === 'evaluation' ? 'active' : ''} onClick={() => setMode('evaluation')}>
              New session
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'existing'}
              className={mode === 'existing' ? 'active' : ''}
              onClick={() => setMode('existing')}
            >
              Existing token
            </button>
          </div>
          <form onSubmit={submit} className="auth-form">
            {mode === 'signup' ? (
              <>
                <label>Name<input required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} /></label>
                <label>Email<input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
                <label>Password<input required type="password" minLength={8} maxLength={72} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
                <label>
                  Delivery location
                  <select
                    required
                    value={address}
                    disabled={citiesLoading || !availableCities.length}
                    onChange={(event) => setAddress(event.target.value)}
                  >
                    <option value="" disabled>
                      {citiesLoading ? 'Loading cities…' : citiesError ? 'Cities unavailable' : 'Select a city'}
                    </option>
                    {availableCities.map((availableCity) => (
                      <option key={availableCity} value={availableCity}>{availableCity}</option>
                    ))}
                  </select>
                </label>
                <div className="form-row">
                  <label>Food preference<select value={diet} onChange={(event) => setDiet(event.target.value as EvalProfile['diet'])}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="nonveg">Non-vegetarian</option></select></label>
                  <label>Budget <span className="currency">₹</span><input required type="number" min="0" value={budget} onChange={(event) => setBudget(event.target.value)} /></label>
                </div>
                <label>Allergens <span className="field-hint">comma separated</span><input value={allergens} onChange={(event) => setAllergens(event.target.value)} placeholder="peanuts, dairy" /></label>
              </>
            ) : mode === 'login' ? (
              <>
                <label>Email<input required type="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
                <label>Password<input required type="password" maxLength={72} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
              </>
            ) : mode === 'evaluation' ? (
              <>
                <label>
                  Your city
                  <select
                    required
                    value={selectedCity}
                    disabled={citiesLoading || !availableCities.length}
                    onChange={(event) => setCity(event.target.value)}
                  >
                    <option value="" disabled>
                      {citiesLoading ? 'Loading cities…' : citiesError ? 'Cities unavailable' : 'Select a city'}
                    </option>
                    {availableCities.map((availableCity) => (
                      <option key={availableCity} value={availableCity}>{availableCity}</option>
                    ))}
                  </select>
                </label>
                <div className="form-row">
                  <label>
                    Food preference
                    <select
                      value={diet}
                      onChange={(event) => setDiet(event.target.value as EvalProfile['diet'])}
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="nonveg">Non-vegetarian</option>
                    </select>
                  </label>
                  <label>
                    Budget <span className="currency">₹</span>
                    <input
                      required
                      type="number"
                      min="0"
                      value={budget}
                      onChange={(event) => setBudget(event.target.value)}
                    />
                  </label>
                </div>
                <label>
                  Allergens <span className="field-hint">comma separated</span>
                  <input
                    value={allergens}
                    onChange={(event) => setAllergens(event.target.value)}
                    placeholder="peanuts, dairy"
                  />
                </label>
              </>
            ) : (
              <label>
                Bearer token
                <input
                  required
                  type="password"
                  autoComplete="current-password"
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                  placeholder="Paste your session token"
                />
              </label>
            )}
            {(error || notice) && <p className="form-error" role="alert">{error || notice}</p>}
            {(mode === 'signup' || mode === 'evaluation') && citiesError && (
              <p className="form-error" role="alert">{citiesError}</p>
            )}
            <button
              className="button-primary auth-submit"
              type="submit"
              disabled={busy || ((mode === 'signup' || mode === 'evaluation') && (citiesLoading || !availableCities.length))}
            >
              {busy ? <span className="spinner" /> : <Sparkles size={17} />}
              {busy
                ? 'Please wait…'
                : mode === 'signup'
                  ? 'Create account'
                  : mode === 'login'
                    ? 'Log in'
                    : mode === 'evaluation'
                      ? 'Start my session'
                      : 'Continue securely'}
            </button>
          </form>
          <p className="auth-note">
            <ShieldCheck size={15} />
            Your session token stays in this browser tab and is never shown in chat.
          </p>
          <p className="backend-auth-note">
            Account sessions and evaluation sessions use authenticated bearer tokens.
          </p>
        </div>
      </section>
    </main>
  )
}

function Brand({ small = false }: { small?: boolean }) {
  return (
    <div className={`brand ${small ? 'brand-small' : ''}`}>
      <div className="brand-mark"><Sparkles size={small ? 17 : 20} strokeWidth={2.4} /></div>
      <span>Twiggy<span className="brand-genie">Genie</span></span>
    </div>
  )
}

function Sidebar({
  profile,
  conversations,
  activeConversation,
  onNew,
  onOpen,
  onLogout,
  onCart,
  onOrders,
  onProfile,
}: {
  profile: EvalProfile | null
  conversations: string[]
  activeConversation: string | null
  onNew: () => void
  onOpen: (id: string) => void
  onLogout: () => void
  onCart: () => void
  onOrders: () => void
  onProfile: () => void
}) {
  return (
    <aside className="left-sidebar">
      <Brand small />
      <button className="new-chat-button" onClick={onNew}>
        <MessageSquarePlus size={17} /> New conversation
        <span className="shortcut">⌘ K</span>
      </button>
      <div className="sidebar-label">YOUR CONVERSATIONS</div>
      <nav className="conversation-list" aria-label="Conversation history">
        {conversations.length === 0 ? (
          <p className="sidebar-empty">Your recent chats will appear here.</p>
        ) : (
          conversations.map((id, index) => (
            <button
              key={id}
              className={`conversation-link ${activeConversation === id ? 'selected' : ''}`}
              onClick={() => onOpen(id)}
              title={id}
            >
              <MessageSquarePlus size={15} />
              <span>{index === 0 ? 'Recent conversation' : `Conversation ${conversations.length - index}`}</span>
              {activeConversation === id && <span className="active-dot" />}
            </button>
          ))
        )}
      </nav>
      <div className="sidebar-bottom">
        <div className="profile-card">
          <div className="avatar">{profile?.city?.[0]?.toUpperCase() ?? 'G'}</div>
          <div className="profile-text">
            <strong>{getUserName(profile)}</strong>
            <span>{profile ? `${profile.diet} · ₹${profile.budget}` : 'Preferences unavailable'}</span>
          </div>
        </div>
        {profile?.allergens.length ? (
          <div className="allergen-note">Avoiding {profile.allergens.join(', ')}</div>
        ) : null}
        <button type="button" className="profile-navigation-button" onClick={onCart}>
          <ShoppingBag size={16} /> Cart
        </button>
        <button type="button" className="profile-navigation-button" onClick={onOrders}>
          <History size={16} /> Order history
        </button>
        <button type="button" className="profile-navigation-button" onClick={onProfile}>
          <UserRound size={16} /> Profile
        </button>
        <button className="logout-button" onClick={onLogout}>
          <LogOut size={16} /> Log out
        </button>
      </div>
    </aside>
  )
}

function CartPanel({
  cart,
  busy,
  onRefresh,
  onPreview,
  onUpdate,
  onRemove,
  onClear,
}: {
  cart: Cart | null
  busy: boolean
  onRefresh: () => void
  onPreview: () => void
  onUpdate: (itemId: string, quantity: number) => void
  onRemove: (itemId: string) => void
  onClear: () => void
}) {
  const restaurantName = cart?.items[0]?.restaurant_name
  return (
    <aside className="cart-sidebar">
      <div className="cart-header">
        <div>
          <span className="eyebrow">YOUR ORDER</span>
          <h2>Live cart <span className="cart-count">{cart?.items.length ?? 0}</span></h2>
        </div>
        <button className="icon-button" onClick={onRefresh} aria-label="Refresh cart" title="Refresh cart">
          <ArrowDown size={17} />
        </button>
      </div>
      {busy ? (
        <div className="cart-loading" aria-label="Loading cart">
          <div className="skeleton skeleton-line" />
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-card" />
        </div>
      ) : cart?.items.length ? (
        <>
          <div className="restaurant-cart-label">
            <span className="restaurant-icon"><Utensils size={15} /></span>
            <div><strong>{restaurantName}</strong><span>Current restaurant</span></div>
          </div>
          <div className="cart-items">
            {cart.items.map((item) => (
              <article className="cart-item" key={item.id}>
                <div className="dish-dot" />
                <div className="cart-item-main">
                  <strong>{item.dish_name}</strong>
                  <span>₹{item.unit_price} each</span>
                  <div className="quantity-control" aria-label={`Quantity for ${item.dish_name}`}>
                    <button
                      aria-label={`Decrease ${item.dish_name} quantity`}
                      disabled={item.quantity <= 1}
                      onClick={() => onUpdate(item.id, item.quantity - 1)}
                    >−</button>
                    <span>{item.quantity}</span>
                    <button
                      aria-label={`Increase ${item.dish_name} quantity`}
                      onClick={() => onUpdate(item.id, item.quantity + 1)}
                    >+</button>
                  </div>
                </div>
                <div className="cart-item-end">
                  <strong>₹{item.line_total}</strong>
                  <button
                    aria-label={`Remove ${item.dish_name}`}
                    className="remove-item"
                    onClick={() => onRemove(item.id)}
                  ><X size={14} /></button>
                </div>
              </article>
            ))}
          </div>
          <div className="cart-total">
            <div><span>Subtotal</span><strong>₹{cart.total_amount}</strong></div>
            <div className="total-row"><span>Total</span><strong>₹{cart.total_amount}</strong></div>
            <p>Delivery fees, if any, are shown in your order preview.</p>
          </div>
          <button className="button-primary checkout-button" onClick={onPreview}>
            Preview order <ArrowUp size={16} />
          </button>
          <button className="text-button clear-cart-button" onClick={onClear} disabled={busy}>
            Clear cart
          </button>
          <div className="secure-caption"><ShieldCheck size={14} /> You’ll confirm before placing</div>
        </>
      ) : (
        <div className="empty-cart">
          <div className="empty-cart-illustration"><ShoppingBag size={24} /></div>
          <strong>Your cart is taking a little break</strong>
          <p>Ask Genie to find something delicious and add it here.</p>
          <button className="text-button" onClick={onPreview}>Ask Genie for ideas</button>
        </div>
      )}
    </aside>
  )
}

function OrderHistoryPanel({
  orders,
  limit,
  hasMore,
  loading,
  error,
  onClose,
  onRefresh,
  onLoadMore,
  onTrack,
}: {
  orders: OrderHistoryEntry[]
  limit: number
  hasMore: boolean
  loading: boolean
  error: string
  onClose: () => void
  onRefresh: () => void
  onLoadMore: () => void
  onTrack: (orderId: string) => void
}) {
  return (
    <aside className="cart-sidebar order-history-panel" aria-label="Order history">
      <div className="cart-header">
        <div>
          <span className="eyebrow">YOUR ORDERS</span>
          <h2>Order history</h2>
        </div>
        <div className="history-panel-actions">
          <button className="icon-button" onClick={onRefresh} aria-label="Refresh order history">
            <ArrowDown size={17} />
          </button>
          <button className="icon-button history-close" onClick={onClose} aria-label="Close order history">
            <X size={17} />
          </button>
        </div>
      </div>
      {error && (
        <div className="history-error" role="alert">
          <span>{error}</span>
          <button className="text-button" onClick={onRefresh}>Retry</button>
        </div>
      )}
      {loading && orders.length === 0 ? (
        <div className="cart-loading" aria-label="Loading order history">
          <div className="skeleton skeleton-card" />
          <div className="skeleton skeleton-card" />
        </div>
      ) : orders.length ? (
        <>
          <div className="history-order-list">
            {orders.map((order) => (
              <article className="history-order-card" key={order.id}>
                <div className="history-order-heading">
                  <div>
                    <strong>{order.restaurant_name}</strong>
                    <span>Order #{order.short_id}</span>
                  </div>
                  <span className={`history-status ${order.status.toLowerCase()}`}>
                    {order.status.replaceAll('_', ' ')}
                  </span>
                </div>
                <p className="history-order-items">
                  {order.items.map((item) => `${item.quantity} × ${item.dish_name}`).join(' · ')}
                </p>
                <div className="history-order-meta">
                  <span>{new Date(order.created_at).toLocaleString()}</span>
                  <strong>₹{order.total_amount}</strong>
                </div>
                {order.eta_minutes != null && (
                  <p className="history-order-eta">Estimated delivery: about {order.eta_minutes} min</p>
                )}
                <button
                  type="button"
                  className="text-button history-track-button"
                  onClick={() => onTrack(order.id)}
                >
                  Track order
                </button>
              </article>
            ))}
          </div>
          {hasMore && (
            <button type="button" className="button-primary history-more-button" onClick={onLoadMore} disabled={loading}>
              {loading ? 'Loading…' : `Load more (showing ${orders.length} of at least ${limit + 1})`}
            </button>
          )}
        </>
      ) : !error ? (
        <div className="empty-cart order-history-empty">
          <div className="empty-cart-illustration"><History size={24} /></div>
          <strong>No previous orders yet</strong>
          <p>Your completed and current orders will appear here.</p>
        </div>
      ) : null}
    </aside>
  )
}

function PreviewCard({
  preview,
  onConfirm,
  onRefresh,
  busy,
}: {
  preview: OrderPreview
  onConfirm: (large: boolean) => void
  onRefresh: () => void
  busy: boolean
}) {
  const [expired, setExpired] = useState(false)
  const restaurant = preview.items[0]?.restaurant_name ?? 'Restaurant'
  useEffect(() => {
    const delay = Math.max(0, new Date(preview.expires_at).getTime() - Date.now())
    const timer = window.setTimeout(() => setExpired(true), delay)
    return () => window.clearTimeout(timer)
  }, [preview.expires_at])
  return (
    <section className="preview-card" aria-label="Order preview">
      <div className="preview-heading">
        <div className="preview-check"><Check size={18} /></div>
        <div><span className="eyebrow">ORDER PREVIEW</span><h3>One last look</h3></div>
        <span className="preview-state">{expired ? 'Preview expired' : 'Awaiting confirmation'}</span>
      </div>
      <div className="preview-restaurant"><Utensils size={15} /> {restaurant}</div>
      <div className="preview-items">
        {preview.items.map((item) => (
          <div className="preview-line" key={item.id}>
            <span>{item.quantity} × {item.dish_name}<small>₹{item.unit_price} each</small></span>
            <strong>₹{item.line_total}</strong>
          </div>
        ))}
      </div>
      <div className="preview-details">
        <span><Clock3 size={15} /> Estimated delivery</span>
        <strong>About {preview.eta_minutes} min</strong>
      </div>
      <div className="preview-details fee-line">
        <span>Fees</span><strong>No separate fee</strong>
      </div>
      <div className="preview-total"><span>Total</span><strong>₹{preview.total_amount}</strong></div>
      {preview.requires_additional_confirmation && (
        <div className="large-order-note">
          <CircleHelp size={16} />
          This order is over ₹2,000 and needs an additional confirmation.
        </div>
      )}
      <p className="preview-expiry">This preview expires {new Date(preview.expires_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.</p>
      <button
        className="button-primary confirm-button"
        onClick={() => expired ? onRefresh() : onConfirm(preview.requires_additional_confirmation)}
        disabled={busy}
      >
        {busy ? <span className="spinner" /> : expired ? <Clock3 size={17} /> : <Check size={17} />}
        {expired ? 'Create a fresh preview' : preview.requires_additional_confirmation ? 'Confirm large order' : 'Yes, place this order'}
      </button>
      <p className="confirm-footnote">Only this button sends an explicit confirmation message to Genie.</p>
    </section>
  )
}

function OrderCard({ order, onTrack, onCancel }: { order: OrderData; onTrack: () => void; onCancel: () => void }) {
  const statuses = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
  const progress = statuses.indexOf(order.status)
  const [copied, setCopied] = useState(false)
  async function copyOrderId() {
    try {
      await navigator.clipboard.writeText(order.id)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }
  return (
    <section className="order-card" aria-label="Order status">
      <div className="order-card-heading">
        <div className="order-icon"><ShoppingBag size={17} /></div>
        <div>
          <span className="eyebrow">ORDER STATUS</span>
          <h3>{order.status === 'CANCELLED' ? 'Order cancelled' : `Order ${order.status.toLowerCase().replaceAll('_', ' ')}`}</h3>
        </div>
        <button className="icon-button" onClick={onTrack} aria-label="Refresh order status">
          <ArrowDown size={16} />
        </button>
      </div>
      <div className="order-reference">
        <span>Order #{order.id.slice(0, 8)}</span>
        <button
          type="button"
          className="order-copy-button"
          onClick={() => void copyOrderId()}
          aria-label={`Copy full order ID ${order.id}`}
          title={order.id}
        >
          <Copy size={13} />
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <div className="order-item-summary">
        <strong>{order.items[0]?.restaurant_name ?? order.city}</strong>
        <span>{order.items.map((item) => `${item.quantity} × ${item.dish_name}`).join(' · ')}</span>
      </div>
      {order.status !== 'CANCELLED' && (
        <div className="status-steps">
          {statuses.map((status, index) => (
            <div className={`status-step ${index <= progress ? 'complete' : ''}`} key={status}>
              <span className="status-node">{index < progress ? <Check size={11} /> : index + 1}</span>
              <span>{status.replaceAll('_', ' ')}</span>
            </div>
          ))}
        </div>
      )}
      <div className="order-card-foot">
        <span><Clock3 size={15} /> ETA about {order.eta_minutes} min</span>
        <button className="text-button" onClick={onCancel}>Ask to cancel</button>
      </div>
    </section>
  )
}

function toolDisplayName(name: string) {
  const names: Record<string, string> = {
    search_restaurants: 'Searching restaurants',
    get_menu: 'Checking the menu',
    get_weather_recommendations: 'Checking weather and food picks',
    add_to_cart: 'Updating your cart',
    remove_from_cart: 'Updating your cart',
    view_cart: 'Checking your cart',
    preview_order: 'Preparing order preview',
    place_order: 'Placing your order',
    track_order: 'Tracking your order',
    get_order_history: 'Finding previous orders',
    cancel_order: 'Processing cancellation',
  }
  return names[name] || name.replaceAll('_', ' ')
}

function MessageBubble({ message, onConfirm, onRefreshPreview, onTrack, onCancel, busy, streaming }: {
  message: VisibleMessage
  onConfirm: (large: boolean) => void
  onRefreshPreview: () => void
  onTrack: () => void
  onCancel: () => void
  busy: boolean
  streaming: boolean
}) {
  return (
    <article className={`message-row ${message.role}`}>
      {message.role === 'assistant' && (
        <div className="assistant-avatar"><Sparkles size={15} /></div>
      )}
      <div className="message-content">
        <div className="message-author">{message.role === 'assistant' ? 'Genie' : 'You'}</div>
        <div className={`message-bubble ${message.role}`}>
          {message.content}
          {streaming && message.role === 'assistant' ? <span className="streaming-cursor" aria-label="Generating response" /> : null}
        </div>
        {message.traces?.length ? (
          <details className="tool-activity" aria-label="Tool execution trace">
            <summary>
              <span className="tool-activity-title">
                {message.traces.some((trace) => trace.status === 'running')
                  ? 'Working'
                  : message.traces.some((trace) => trace.status === 'error')
                    ? 'Some steps need attention'
                    : 'Completed'}
              </span>
              <span className="tool-activity-count">{message.traces.length} step{message.traces.length === 1 ? '' : 's'}</span>
            </summary>
            <div className="tool-traces">
              {message.traces.map((trace) => (
                <div className={`tool-trace ${trace.status}`} key={trace.id}>
                  <span className="trace-check">
                    {trace.status === 'running' ? <span className="tool-spinner" /> : trace.status === 'success' ? <Check size={11} /> : <X size={11} />}
                  </span>
                  <span><strong>{toolDisplayName(trace.name)}</strong></span>
                </div>
              ))}
            </div>
          </details>
        ) : null}
        {message.preview && (
          <PreviewCard preview={message.preview} onConfirm={onConfirm} onRefresh={onRefreshPreview} busy={busy} />
        )}
        {message.order && (
          <OrderCard
            order={message.order}
            onTrack={onTrack}
            onCancel={onCancel}
          />
        )}
      </div>
    </article>
  )
}

function WeatherPicks({
  token,
  defaultCity,
  city,
  availableCities,
  onCityChange,
  onPrompt,
}: {
  token: string
  defaultCity?: string
  city: string
  availableCities: string[]
  onCityChange: (city: string) => void
  onPrompt: (prompt: string) => void
}) {
  const mealLabels: Record<WeatherRecommendations['meal_period'], string> = {
    breakfast: 'Breakfast',
    lunch: 'Lunch',
    dinner: 'Dinner',
    late_night: 'Late-night',
  }
  const [weather, setWeather] = useState<WeatherRecommendations | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void getWeatherRecommendations(token, city || undefined)
      .then((result) => {
        if (active) setWeather(result)
      })
      .catch((caught: unknown) => {
        if (active) setError(caught instanceof Error ? caught.message : 'Could not load weather picks.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [token, city])

  return (
    <section className="weather-picks" aria-label="Weather-based food suggestions">
      <div className="weather-picks-heading">
        <div>
          <span className="eyebrow">A LITTLE INSPIRATION</span>
          <h2>
            <Sparkles size={16} />
            {weather ? `${mealLabels[weather.meal_period]} picks` : 'Weather picks'}
          </h2>
        </div>
        <label className="weather-city">
          <span className="sr-only">Weather city</span>
          <select
            value={city}
            onChange={(event) => {
              onCityChange(event.target.value)
              setLoading(true)
              setError('')
            }}
          >
            <option value="">
              {defaultCity ? `My profile city (${defaultCity})` : 'My profile city'}
            </option>
            {availableCities.map((option) => (
              <option key={option} value={option}>{option}</option>
            ))}
          </select>
        </label>
      </div>
      {loading ? (
        <p className="weather-status" role="status">Checking today’s weather…</p>
      ) : error ? (
        <p className="weather-status error" role="alert">{error}</p>
      ) : weather ? (
        <>
          <p className="weather-summary">
            {weather.weather_description && weather.temperature_c !== null
              ? `${weather.weather_description}, ${Math.round(weather.temperature_c)}°C in ${weather.city}. `
              : ''}
            {weather.summary}
          </p>
          {weather.recommendations.length ? (
            <div className="weather-picks-list">
              {weather.recommendations.map((pick) => (
                <button
                  type="button"
                  className="weather-pick"
                  key={pick.dish_id}
                  onClick={() => onPrompt(`Find ${pick.dish_name} from ${pick.restaurant_name}.`)}
                >
                  <span className="weather-pick-main">
                    <strong>{pick.dish_name}</strong>
                    <span>{pick.restaurant_name} · {pick.cuisine}</span>
                  </span>
                  <span className="weather-pick-price">₹{pick.price}</span>
                  <span className="weather-pick-reason">{pick.reason}</span>
                </button>
              ))}
            </div>
          ) : (
            <p className="weather-status">No open dishes match your current preferences and budget.</p>
          )}
        </>
      ) : null}
    </section>
  )
}

function Welcome({
  onPrompt,
  token,
  defaultCity,
  availableCities,
  weatherCity,
  onWeatherCityChange,
}: {
  onPrompt: (prompt: string) => void
  token: string
  defaultCity?: string
  availableCities: string[]
  weatherCity: string
  onWeatherCityChange: (city: string) => void
}) {
  return (
    <div className="welcome">
      <div className="welcome-orb"><span>✦</span></div>
      <span className="eyebrow">YOUR PERSONAL FOOD COMPANION</span>
      <h1>What sounds<br />good <em>today?</em></h1>
      <p>Tell me what you’re craving. I’ll find the right place and take care of the details.</p>
      <div className="suggestion-grid">
        {suggestions.map(({ icon: Icon, text, tone }) => (
          <button className="suggestion-card" key={text} onClick={() => onPrompt(text)}>
            <span className={`suggestion-icon ${tone}`}><Icon size={17} /></span>
            <span>{text}</span><ArrowUp size={14} className="suggestion-arrow" />
          </button>
        ))}
      </div>
      <WeatherPicks
        token={token}
        defaultCity={defaultCity}
        availableCities={availableCities}
        city={weatherCity}
        onCityChange={onWeatherCityChange}
        onPrompt={onPrompt}
      />
      <div className="welcome-note"><ShieldCheck size={14} /> Your dietary preferences are always respected</div>
    </div>
  )
}

const PROFILE_ALLERGENS = ['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']

function ProfileModal({
  profile,
  availableCities,
  busy,
  message,
  error,
  onClose,
  onSave,
}: {
  profile: AccountProfile
  availableCities: string[]
  busy: boolean
  message: string
  error: string
  onClose: () => void
  onSave: (patch: Partial<Pick<AccountProfile, 'address' | 'diet' | 'allergens' | 'default_budget'>>) => void
}) {
  const [editing, setEditing] = useState(false)
  const [address, setAddress] = useState(profile.city ?? '')
  const [diet, setDiet] = useState(profile.diet)
  const [allergens, setAllergens] = useState<string[]>(profile.allergens)
  const [budget, setBudget] = useState(String(profile.default_budget ?? 0))

  function startEdit() {
    setAddress(profile.city ?? '')
    setDiet(profile.diet)
    setAllergens(profile.allergens)
    setBudget(String(profile.default_budget ?? 0))
    setEditing(true)
  }

  return (
    <div className="profile-modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section className="profile-modal" role="dialog" aria-modal="true" aria-label="Profile">
        <div className="profile-modal-heading">
          <div><span className="eyebrow">YOUR ACCOUNT</span><h2>Profile</h2></div>
          <button className="icon-button" onClick={onClose} aria-label="Close profile"><X size={18} /></button>
        </div>
        {message && <p className="profile-success" role="status">{message}</p>}
        {error && <p className="profile-error" role="alert">{error}</p>}
        {!editing ? (
          <>
            <dl className="profile-details">
              <div><dt>Name</dt><dd>{profile.name}</dd></div>
              <div><dt>Email</dt><dd>{profile.email}</dd></div>
              <div><dt>Delivery location</dt><dd>{profile.city || profile.address || 'Not set'}</dd></div>
              <div><dt>Diet</dt><dd>{profile.diet === 'veg' ? 'Vegetarian' : profile.diet === 'jain' ? 'Jain' : 'Non-vegetarian'}</dd></div>
              <div><dt>Allergens</dt><dd>{profile.allergens.join(', ') || 'None'}</dd></div>
              <div><dt>Default budget</dt><dd>{profile.default_budget == null ? 'Not set' : `₹${profile.default_budget}`}</dd></div>
            </dl>
            <button className="button-primary profile-save" onClick={startEdit}>Edit Profile</button>
          </>
        ) : (
          <form className="profile-edit-form" onSubmit={(event) => {
            event.preventDefault()
            onSave({ address: address.trim(), diet, allergens, default_budget: Number(budget) })
          }}>
            <label>
              Delivery location
              <select
                required
                value={address}
                disabled={!availableCities.length}
                onChange={(event) => setAddress(event.target.value)}
              >
                <option value="" disabled>Select a city</option>
                {availableCities.map((cityOption) => (
                  <option key={cityOption} value={cityOption}>{cityOption}</option>
                ))}
              </select>
            </label>
            <label>Diet preference<select value={diet} onChange={(event) => setDiet(event.target.value as AccountProfile['diet'])}>
              <option value="veg">Vegetarian</option>
              <option value="nonveg">Non-vegetarian</option>
              <option value="jain">Jain</option>
            </select></label>
            <fieldset className="allergen-options"><legend>Allergens</legend>
              {PROFILE_ALLERGENS.map((allergen) => (
                <label key={allergen}>
                  <input type="checkbox" checked={allergens.includes(allergen)} onChange={(event) => setAllergens((current) => event.target.checked ? [...current, allergen] : current.filter((item) => item !== allergen))} />
                  {allergen === 'tree_nut' ? 'Tree nut' : allergen[0].toUpperCase() + allergen.slice(1)}
                </label>
              ))}
            </fieldset>
            <label>Default budget<input required type="number" min="0" value={budget} onChange={(event) => setBudget(event.target.value)} /></label>
            <div className="profile-actions">
              <button type="button" className="text-button" onClick={() => setEditing(false)}>Cancel</button>
              <button className="button-primary" type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
            </div>
          </form>
        )}
      </section>
    </div>
  )
}

function App() {
  const [session, setSession] = useState<UserSession | null>(() => readSession())
  const [weatherCity, setWeatherCity] = useState('')
  const [availableCities, setAvailableCities] = useState<string[]>([])
  const [citiesLoading, setCitiesLoading] = useState(true)
  const [citiesError, setCitiesError] = useState('')
  const [conversations, setConversations] = useState<string[]>(() => getConversationIds(CONVERSATIONS_KEY))
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<VisibleMessage[]>([])
  const [draft, setDraft] = useState('')
  const [cart, setCart] = useState<Cart | null>(null)
  const [cartBusy, setCartBusy] = useState(false)
  const [orders, setOrders] = useState<OrderHistoryEntry[]>([])
  const [ordersLimit, setOrdersLimit] = useState(10)
  const [ordersHasMore, setOrdersHasMore] = useState(false)
  const [ordersBusy, setOrdersBusy] = useState(false)
  const [ordersError, setOrdersError] = useState('')
  const [sending, setSending] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [error, setError] = useState('')
  const [retryMessage, setRetryMessage] = useState('')
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false)
  const [ordersDrawerOpen, setOrdersDrawerOpen] = useState(false)
  const [accountProfile, setAccountProfile] = useState<AccountProfile | null>(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const [profileBusy, setProfileBusy] = useState(false)
  const [profileMessage, setProfileMessage] = useState('')
  const [profileError, setProfileError] = useState('')
  const [streamingMessageId, setStreamingMessageId] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const conversationScrollRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  const pendingPreview = useMemo(() => getPendingPreview(messages), [messages])
  const submitVoiceMessage = useCallback(
    (
      text: string,
      onComplete: (response: string) => void,
    ) => {
      void submitMessage(text, { onComplete, voiceLanguage: 'en' })
    },
    [session, conversationId, sending],
  )
  const voice = useVoiceAssistant(submitVoiceMessage)

  useEffect(() => {
    let active = true
    void getAvailableCities()
      .then((cities) => {
        if (active) setAvailableCities(cities)
      })
      .catch((caught: unknown) => {
        if (active) {
          setCitiesError(caught instanceof Error ? caught.message : 'Could not load available cities.')
        }
      })
      .finally(() => {
        if (active) setCitiesLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!session) return
    void refreshCart(session.token)
    void getAccountProfile(session.token)
      .then(setAccountProfile)
      .catch(() => setAccountProfile(null))
  }, [session])

  useEffect(() => {
    const container = conversationScrollRef.current
    if (!container) return
    if (typeof container.scrollTo === 'function') {
      container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' })
    } else {
      container.scrollTop = container.scrollHeight
    }
  }, [messages, sending])

  async function refreshCart(token = session?.token) {
    if (!token) return
    setCartBusy(true)
    try {
      setCart(await getCart(token))
    } catch (caught) {
      handleApiError(caught)
    } finally {
      setCartBusy(false)
    }
  }

  async function refreshOrderHistory(limit = ordersLimit) {
    if (!session) return
    setOrdersBusy(true)
    setOrdersError('')
    try {
      const history = await getOrderHistory(session.token, { limit })
      setOrders(history.orders)
      setOrdersLimit(history.limit)
      setOrdersHasMore(history.has_more)
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        handleApiError(caught)
      } else {
        setOrdersError(caught instanceof Error ? caught.message : 'Could not load order history.')
      }
    } finally {
      setOrdersBusy(false)
    }
  }

  function handleApiError(caught: unknown) {
    if (caught instanceof ApiError && caught.status === 401) {
      logout()
      setError('Your session expired. Start or reopen a session to continue.')
      return
    }
    setError(caught instanceof Error ? caught.message : 'Something went wrong. Please try again.')
  }

  function logout() {
    sessionStorage.removeItem(SESSION_KEY)
    sessionStorage.removeItem(CONVERSATIONS_KEY)
    setSession(null)
    setWeatherCity('')
    setConversationId(null)
    setMessages([])
    setConversations([])
    setCart(null)
    setOrders([])
    setOrdersDrawerOpen(false)
  }

  function newConversation() {
    setConversationId(null)
    setMessages([])
    setError('')
    setDrawerOpen(false)
    textareaRef.current?.focus()
  }

  async function openConversation(id: string) {
    if (!session) return
    setLoadingHistory(true)
    setConversationId(id)
    setError('')
    setDrawerOpen(false)
    try {
      const history = await getConversationHistory(session.token, id)
      setMessages(extractAgentArtifacts(history.messages))
    } catch (caught) {
      handleApiError(caught)
    } finally {
      setLoadingHistory(false)
    }
  }

  async function submitMessage(
    text = draft,
    options?: {
      onComplete?: (response: string) => void
      voiceLanguage?: VoiceLanguageCode
    },
  ) {
    const message = text.trim()
    if (!message || !session || sending) return
    setDraft('')
    setError('')
    setRetryMessage('')
    setSending(true)
    const temporaryId = `user-${Date.now()}`
    setMessages((current) => [
      ...current,
      { id: temporaryId, role: 'user', content: message },
    ])
    const assistantId = `assistant-stream-${Date.now()}`
    setStreamingMessageId(assistantId)
    setMessages((current) => [
      ...current,
      { id: assistantId, role: 'assistant', content: '' },
    ])
    try {
      const result = await sendChatStream(
        session.token,
        message,
        conversationId,
        {
          onTextDelta: (text) => {
            setMessages((current) => current.map((entry) =>
              entry.id === assistantId
                ? { ...entry, content: `${entry.content}${text}` }
                : entry
            ))
          },
          onEvent: (eventName, data) => {
            if (eventName === 'tool_started' || eventName === 'tool_completed' || eventName === 'tool_failed') {
              const toolName = String(data.tool_name || 'tool')
              const callId = String(data.tool_call_id || toolName)
              const status = eventName === 'tool_started'
                ? 'running'
                : eventName === 'tool_completed'
                  ? 'success'
                  : 'error'
              setMessages((current) => current.map((entry) => {
                if (entry.id !== assistantId) return entry
                const traces = [...(entry.traces || [])]
                const index = traces.findIndex((trace) => trace.id === callId)
                const trace = {
                  id: callId,
                  name: toolName,
                  status: status as 'running' | 'success' | 'error',
                  summary: eventName === 'tool_completed'
                    ? String(data.summary || 'Completed')
                    : eventName === 'tool_failed'
                      ? String(data.error || 'Failed')
                      : String(data.description || 'Running'),
                }
                if (index >= 0) traces[index] = trace
                else traces.push(trace)
                return { ...entry, traces }
              }))
              if (eventName === 'tool_completed') {
                if (toolName === 'add_to_cart' || toolName === 'remove_from_cart') {
                  void refreshCart(session.token)
                  setMessages((current) => current.map((entry) => ({ ...entry, preview: undefined })))
                }
                if (
                  ordersDrawerOpen &&
                  (toolName === 'get_order_history' || toolName === 'track_order' || toolName === 'cancel_order')
                ) {
                  void refreshOrderHistory()
                }
              }
            }
          },
          ...(options?.voiceLanguage ? { voiceLanguage: options.voiceLanguage } : {}),
          ...(weatherCity ? { weatherCity } : {}),
        },
      )
      setConversationId(result.conversation_id)
      setConversations((current) => {
        const next = [result.conversation_id, ...current.filter((id) => id !== result.conversation_id)]
        sessionStorage.setItem(CONVERSATIONS_KEY, JSON.stringify(next))
        return next
      })
      if (!result.trace) {
        const history = await getConversationHistory(session.token, result.conversation_id)
        setMessages(extractAgentArtifacts(history.messages))
      } else {
        setMessages((current) => current.map((entry) =>
          entry.id === assistantId
            ? { ...entry, content: result.response, traces: result.trace }
            : entry
        ))
      }
      await refreshCart(session.token)
      options?.onComplete?.(result.response)
    } catch (caught) {
      setMessages((current) => current.filter((entry) => entry.id !== temporaryId))
      setRetryMessage(message)
      handleApiError(caught)
    } finally {
      setSending(false)
      setStreamingMessageId(null)
    }
  }

  async function changeQuantity(itemId: string, quantity: number) {
    if (!session) return
    try {
      setCart(await updateCartItem(session.token, itemId, quantity))
      setMessages((current) => current.map((message) => ({ ...message, preview: undefined })))
      setError('')
    } catch (caught) {
      handleApiError(caught)
    }
  }

  async function deleteItem(itemId: string) {
    if (!session) return
    try {
      setCart(await removeCartItem(session.token, itemId))
      setMessages((current) => current.map((message) => ({ ...message, preview: undefined })))
      setError('')
    } catch (caught) {
      handleApiError(caught)
    }
  }

  function openOrderHistory() {
    setDrawerOpen(false)
    setCartDrawerOpen(false)
    setOrdersDrawerOpen(true)
    void refreshOrderHistory(orders.length ? ordersLimit : 10)
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void submitMessage()
    }
  }

  if (!session) {
    return (
      <AuthScreen
        availableCities={availableCities}
        citiesLoading={citiesLoading}
        citiesError={citiesError}
        onSession={(nextSession) => {
          setWeatherCity('')
          setSession(nextSession)
        }}
        notice={error}
      />
    )
  }

  return (
    <main className="app-shell min-h-screen bg-stone-50 text-slate-800">
      <button
        className={`mobile-scrim ${drawerOpen || cartDrawerOpen || ordersDrawerOpen ? 'visible' : ''}`}
        aria-label="Close navigation or cart panel"
        onClick={() => { setDrawerOpen(false); setCartDrawerOpen(false); setOrdersDrawerOpen(false) }}
      />
      <div className={`sidebar-wrap ${drawerOpen ? 'open' : ''}`}>
        <Sidebar
          profile={session.profile}
          conversations={conversations}
          activeConversation={conversationId}
          onNew={newConversation}
          onOpen={(id) => void openConversation(id)}
          onLogout={logout}
          onCart={() => {
            setDrawerOpen(false)
            setOrdersDrawerOpen(false)
            setCartDrawerOpen(true)
          }}
          onOrders={openOrderHistory}
          onProfile={() => {
            setOrdersDrawerOpen(false)
            setProfileMessage('')
            setProfileError('')
            setProfileOpen(true)
          }}
        />
      </div>
      {profileOpen && accountProfile && (
        <ProfileModal
          profile={accountProfile}
          availableCities={availableCities}
          busy={profileBusy}
          message={profileMessage}
          error={profileError}
          onClose={() => setProfileOpen(false)}
          onSave={async (patch) => {
            setProfileBusy(true)
            setProfileMessage('')
            setProfileError('')
            try {
              const updated = await updateAccountProfile(session.token, patch)
              setAccountProfile(updated)
              setSession((current) => current ? {
                ...current,
                profile: current.profile ? {
                  ...current.profile,
                  diet: updated.diet,
                  allergens: updated.allergens,
                  city: updated.city ?? current.profile.city,
                  budget: updated.default_budget ?? 0,
                } : current.profile,
              } : current)
              setProfileMessage('Profile updated successfully.')
            } catch (caught) {
              setProfileError(caught instanceof Error ? caught.message : 'Could not update profile.')
            } finally {
              setProfileBusy(false)
            }
          }}
        />
      )}
      <section className="main-panel">
        <header className="topbar">
          <button className="mobile-menu icon-button" aria-label="Open menu" onClick={() => setDrawerOpen(true)}>
            <MoreHorizontal size={20} />
          </button>
          <div className="topbar-context">
            <span className="online-indicator" />
            <span>Genie is ready</span>
          </div>
          <button className="icon-button help-button" aria-label="Help" title="Ask Genie anything">
            <CircleHelp size={18} />
          </button>
          <button className="mobile-cart-toggle icon-button" aria-label="Open live cart" onClick={() => setCartDrawerOpen(true)}>
            <ShoppingBag size={18} /><span>{cart?.items.length ?? 0}</span>
          </button>
        </header>

        <div ref={conversationScrollRef} className="conversation-scroll">
          {loadingHistory ? (
            <div className="history-skeleton" aria-label="Loading conversation">
              <div className="skeleton skeleton-message user-skeleton" />
              <div className="skeleton skeleton-message" />
              <div className="skeleton skeleton-message short" />
            </div>
          ) : messages.length === 0 ? (
            <Welcome
              onPrompt={(prompt) => void submitMessage(prompt)}
              token={session.token}
              defaultCity={accountProfile?.city ?? session.profile?.city}
              availableCities={availableCities}
              weatherCity={weatherCity}
              onWeatherCityChange={setWeatherCity}
            />
          ) : (
            <div className="message-list">
              {messages.map((message) => (
                <MessageBubble
                  key={message.id}
                  message={message}
                  busy={sending}
                  streaming={message.id === streamingMessageId}
                  onConfirm={(large) => {
                    void submitMessage(large ? 'Confirm large order.' : 'Yes, confirm.')
                  }}
                  onRefreshPreview={() => void submitMessage('Please preview my current cart.')}
                  onTrack={() => {
                    if (message.order) void submitMessage(`Track order ${message.order.id}.`)
                  }}
                  onCancel={() => {
                    if (message.order) void submitMessage(`Cancel order ${message.order.id}.`)
                  }}
                />
              ))}
              {sending && (
                <div className="message-row assistant">
                  <div className="assistant-avatar"><Sparkles size={15} /></div>
                  <div className="message-content">
                    <div className="message-author">Genie</div>
                    <div className="typing-bubble" aria-label="Genie is thinking">
                      <span /><span /><span />
                      <span className="typing-caption">Checking the good stuff…</span>
                    </div>
                  </div>
                </div>
              )}
              <div ref={endRef} />
            </div>
          )}
        </div>
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            <button onClick={() => void refreshCart()} className="text-button">Retry</button>
            {retryMessage && (
              <button onClick={() => void submitMessage(retryMessage)} className="text-button">
                Retry message
              </button>
            )}
            <button aria-label="Dismiss error" onClick={() => setError('')}><X size={15} /></button>
          </div>
        )}
        <div className="composer-wrap">
          <VoiceControl
            active={voice.active}
            paused={voice.paused}
            state={voice.state}
            interimTranscript={voice.interimTranscript}
            error={voice.error}
            onStart={voice.start}
            onStop={voice.stop}
            onPause={voice.pause}
            onResume={voice.resume}
            onRetry={voice.retry}
            onStopSpeaking={voice.stopSpeaking}
          />
          {pendingPreview && (
            <div className="confirmation-reminder">
              <ShieldCheck size={15} />
              Order preview is waiting for your explicit confirmation above.
            </div>
          )}
          <div className="composer">
            <textarea
              ref={textareaRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Tell Genie what you’re craving…"
              aria-label="Message Genie"
              rows={1}
              maxLength={4000}
              disabled={sending}
            />
            <div className="composer-actions">
              <span className="keyboard-hint">Enter to send · Shift+Enter for a new line</span>
              <button
                className="send-button"
                aria-label="Send message"
                onClick={() => void submitMessage()}
                disabled={!draft.trim() || sending}
              >
                {sending ? <span className="spinner light-spinner" /> : <Send size={17} />}
              </button>
            </div>
          </div>
          <p className="disclaimer">Genie uses live menu and order data. Always double-check your order before confirming.</p>
        </div>
      </section>
      <div className={`cart-drawer ${cartDrawerOpen ? 'open' : ''}`}>
        <CartPanel
          cart={cart}
          busy={cartBusy}
          onRefresh={() => void refreshCart()}
          onPreview={() => {
            setCartDrawerOpen(false)
            void submitMessage(cart?.items.length ? 'Please preview my current cart.' : 'Find me something delicious to order.')
          }}
          onUpdate={(id, quantity) => void changeQuantity(id, quantity)}
          onRemove={(id) => void deleteItem(id)}
          onClear={() => {
            setCartDrawerOpen(false)
            void submitMessage('Clear my cart.')
          }}
        />
      </div>
      <div className={`order-history-drawer ${ordersDrawerOpen ? 'open' : ''}`}>
        <OrderHistoryPanel
          orders={orders}
          limit={ordersLimit}
          hasMore={ordersHasMore}
          loading={ordersBusy}
          error={ordersError}
          onClose={() => setOrdersDrawerOpen(false)}
          onRefresh={() => void refreshOrderHistory()}
          onLoadMore={() => {
            const nextLimit = Math.min(50, ordersLimit + 10)
            if (nextLimit > ordersLimit) void refreshOrderHistory(nextLimit)
          }}
          onTrack={(orderId) => {
            setOrdersDrawerOpen(false)
            void submitMessage(`Track order ${orderId}.`)
          }}
        />
      </div>
    </main>
  )
}

export default App
