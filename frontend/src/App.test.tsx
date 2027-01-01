import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { ApiError } from './services/api'
import type {
  Cart,
  ConversationHistory,
  OrderData,
  OrderHistory,
  OrderPreview,
} from './services/api'

vi.mock('./services/api', async () => {
  const actual = await vi.importActual<typeof import('./services/api')>('./services/api')
  return {
    ...actual,
    createEvaluationSession: vi.fn(),
    getCart: vi.fn(),
    getAccountProfile: vi.fn(),
    getAvailableCities: vi.fn(),
    updateAccountProfile: vi.fn(),
    getConversationHistory: vi.fn(),
    getOrderHistory: vi.fn(),
    getWeatherRecommendations: vi.fn(),
    removeCartItem: vi.fn(),
    sendChatStream: vi.fn(),
    signupAccount: vi.fn(),
    updateCartItem: vi.fn(),
  }
})

import {
  createEvaluationSession,
  getAccountProfile,
  getAvailableCities,
  getCart,
  getConversationHistory,
  getOrderHistory,
  getWeatherRecommendations,
  removeCartItem,
  sendChatStream,
  signupAccount,
  updateCartItem,
  updateAccountProfile,
} from './services/api'

const mockedCreateSession = vi.mocked(createEvaluationSession)
const mockedGetCart = vi.mocked(getCart)
const mockedGetAccountProfile = vi.mocked(getAccountProfile)
const mockedGetAvailableCities = vi.mocked(getAvailableCities)
const mockedUpdateAccountProfile = vi.mocked(updateAccountProfile)
const mockedGetHistory = vi.mocked(getConversationHistory)
const mockedGetOrderHistory = vi.mocked(getOrderHistory)
const mockedGetWeatherRecommendations = vi.mocked(getWeatherRecommendations)
const mockedRemoveItem = vi.mocked(removeCartItem)
const mockedSendChat = vi.mocked(sendChatStream)
const mockedSignup = vi.mocked(signupAccount)
const mockedUpdateItem = vi.mocked(updateCartItem)

const cart: Cart = {
  id: 'cart-1',
  restaurant_id: 'restaurant-1',
  items: [{
    id: 'item-1',
    dish_id: 'dish-1',
    dish_name: 'Masala dosa',
    restaurant_id: 'restaurant-1',
    restaurant_name: 'Green Leaf Kitchen',
    quantity: 1,
    unit_price: 180,
    line_total: 180,
  }],
  total_amount: 180,
}

const preview: OrderPreview = {
  confirmation_id: 'confirmation-1',
  cart_id: 'cart-1',
  items: cart.items,
  total_amount: 180,
  eta_minutes: 35,
  expires_at: new Date(Date.now() + 60_000).toISOString(),
  requires_additional_confirmation: false,
}

const order: OrderData = {
  id: 'order-12345678',
  status: 'PLACED',
  total_amount: 180,
  city: 'Bengaluru',
  eta_minutes: 35,
  items: cart.items,
}

const orderHistory: OrderHistory = {
  orders: [{
    id: '12345678-aaaa-bbbb-cccc-123456789abc',
    short_id: '12345678',
    restaurant_name: 'Green Leaf Kitchen',
    items: cart.items,
    total_amount: 180,
    created_at: '2026-12-27T10:30:00Z',
    status: 'PLACED',
    eta_minutes: 35,
  }],
  limit: 10,
  has_more: true,
}

function history(
  messages: ConversationHistory['messages'],
): ConversationHistory {
  return { conversation_id: 'conversation-1', messages }
}

function userMessage(id: string, content: string) {
  return { id, role: 'user', content, metadata: null, created_at: new Date().toISOString() }
}

function assistantMessage(id: string, content: string) {
  return { id, role: 'assistant', content, metadata: null, created_at: new Date().toISOString() }
}

function toolMessage(id: string, name: string, payload: unknown) {
  return {
    id,
    role: 'tool',
    content: JSON.stringify(payload),
    metadata: { name },
    created_at: new Date().toISOString(),
  }
}

function startWithSession() {
  sessionStorage.setItem(
    'twiggy.session',
    JSON.stringify({
      token: 'test-token',
      profile: { diet: 'veg', allergens: ['peanuts'], city: 'Bengaluru', budget: 500 },
    }),
  )
  mockedGetCart.mockResolvedValue(cart)
  mockedGetOrderHistory.mockResolvedValue({ ...orderHistory, orders: [] })
  mockedGetWeatherRecommendations.mockResolvedValue({
    city: 'Bengaluru',
    meal_period: 'lunch',
    weather_available: true,
    temperature_c: 24,
    precipitation_mm: 0,
    weather_description: 'Partly cloudy',
    summary: 'A few popular picks for today’s weather.',
    recommendations: [{
      dish_id: 'D0001',
      dish_name: 'Mysore Masala Dosa',
      restaurant_id: 'R001',
      restaurant_name: 'Green Leaf Kitchen',
      cuisine: 'South Indian',
      price: 180,
      rating: 4.5,
      veg_type: 'veg',
      reason: "A popular local pick for today's conditions.",
    }],
  })
  mockedSendChat.mockResolvedValue({
    conversation_id: 'weather-conversation',
    response: 'Weather picks are ready.',
  })
  mockedGetHistory.mockResolvedValue({
    conversation_id: 'weather-conversation',
    messages: [],
  })
}

beforeEach(() => {
  sessionStorage.clear()
  vi.clearAllMocks()
  mockedGetCart.mockResolvedValue(cart)
  mockedGetAvailableCities.mockResolvedValue(['Bengaluru', 'Mumbai'])
  mockedGetAccountProfile.mockResolvedValue({
    id: 'user-1',
    name: 'Test Diner',
    email: 'diner@example.com',
    address: '1 Food Street',
    city: 'Bengaluru',
    diet: 'veg',
    allergens: ['peanut'],
    default_budget: 500,
  })
})

afterEach(() => cleanup())

describe('Twiggy Genie frontend', () => {
  it('offers voice mode and keeps text chat available', async () => {
    startWithSession()
    const user = userEvent.setup()
    render(<App />)

    const voiceButton = await screen.findByRole('button', { name: 'Start voice mode' })
    expect(screen.queryByLabelText('Voice language')).not.toBeInTheDocument()
    await user.click(voiceButton)

    expect(screen.getByText(/Speech recognition is not supported/i)).toBeInTheDocument()
    expect(screen.getByLabelText('Message Genie')).toBeEnabled()
  }, 10000)

  it('renders an independently scrollable conversation area', async () => {
    startWithSession()
    const scrollSpy = vi.spyOn(HTMLElement.prototype, 'scrollTo')
    render(<App />)

    const conversation = document.querySelector('.conversation-scroll')
    expect(conversation).not.toBeNull()
    expect(conversation).toHaveClass('conversation-scroll')
    await waitFor(() => expect(scrollSpy).toHaveBeenCalled())
    scrollSpy.mockRestore()
  })

  it('shows weather picks and lets the diner choose another city', async () => {
    const user = userEvent.setup()
    startWithSession()
    render(<App />)

    expect(await screen.findByRole('region', { name: 'Weather-based food suggestions' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Lunch picks' })).toBeInTheDocument()
    expect(screen.getByText('Mysore Masala Dosa')).toBeInTheDocument()
    expect(mockedGetWeatherRecommendations).toHaveBeenCalledWith('test-token', undefined)

    await user.selectOptions(screen.getByLabelText('Weather city'), 'Mumbai')
    await waitFor(() => {
      expect(mockedGetWeatherRecommendations).toHaveBeenLastCalledWith('test-token', 'Mumbai')
    })
    await user.type(screen.getByLabelText('Message Genie'), 'What food suits the weather?')
    await user.keyboard('{Enter}')
    await waitFor(() => {
      expect(mockedSendChat).toHaveBeenCalledWith(
        'test-token',
        'What food suits the weather?',
        null,
        expect.objectContaining({ weatherCity: 'Mumbai' }),
      )
    })
  })

  it('creates an evaluation session and stores it without displaying the bearer token', async () => {
    const user = userEvent.setup()
    mockedCreateSession.mockResolvedValue('fresh-secret-token')
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Start my session' }))

    await waitFor(() => expect(mockedCreateSession).toHaveBeenCalledWith({
      diet: 'veg',
      allergens: [],
      city: 'Bengaluru',
      budget: 500,
    }))
    expect(await screen.findByText('Diner in Bengaluru')).toBeInTheDocument()
    expect(screen.queryByText('fresh-secret-token')).not.toBeInTheDocument()
    expect(sessionStorage.getItem('twiggy.session')).toContain('fresh-secret-token')
  })

  it('uses a database-backed delivery city when creating an account', async () => {
    const user = userEvent.setup()
    mockedSignup.mockResolvedValue('new-account-token')
    mockedGetWeatherRecommendations.mockResolvedValue({
      city: 'Mumbai',
      meal_period: 'dinner',
      weather_available: false,
      temperature_c: null,
      precipitation_mm: null,
      weather_description: null,
      summary: 'Weather recommendations are unavailable.',
      recommendations: [],
    })
    render(<App />)

    await user.click(screen.getByRole('tab', { name: 'Sign up' }))
    await waitFor(() => {
      expect(screen.getByLabelText('Delivery location')).toBeEnabled()
    })
    await user.type(screen.getByLabelText('Name'), 'Test Diner')
    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'secure-password')
    await user.selectOptions(screen.getByLabelText('Delivery location'), 'Mumbai')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(mockedSignup).toHaveBeenCalledWith(expect.objectContaining({
      address: 'Mumbai',
    })))
    expect(sessionStorage.getItem('twiggy.session')).toContain('"city":"Mumbai"')
  })

  it('validates an existing bearer token before opening the app', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('tab', { name: 'Existing token' }))
    await user.type(screen.getByLabelText('Bearer token'), 'known-token')
    await user.click(screen.getByRole('button', { name: 'Continue securely' }))

    await waitFor(() => expect(mockedGetCart).toHaveBeenCalledWith('known-token'))
    expect(await screen.findByText('Welcome back')).toBeInTheDocument()
    expect(sessionStorage.getItem('twiggy.session')).toContain('known-token')
  })

  it('shows and edits the authenticated profile', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedUpdateAccountProfile.mockResolvedValue({
      id: 'user-1',
      name: 'Test Diner',
      email: 'diner@example.com',
      address: 'Mumbai',
      city: 'Mumbai',
      diet: 'jain',
      allergens: ['dairy'],
      default_budget: 750,
    })
    render(<App />)

    await user.click(await screen.findByRole('button', { name: 'Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile' })).toBeInTheDocument()
    expect(screen.getByText('diner@example.com')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Edit Profile' }))
    await user.selectOptions(screen.getByLabelText('Delivery location'), 'Mumbai')
    await user.selectOptions(screen.getByLabelText('Diet preference'), 'jain')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(mockedUpdateAccountProfile).toHaveBeenCalled())
    expect(await screen.findByText('Profile updated successfully.')).toBeInTheDocument()
  })

  it('keeps profile navigation clickable during active streaming', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedUpdateAccountProfile.mockResolvedValue({
      id: 'user-1',
      name: 'Test Diner',
      email: 'diner@example.com',
      address: 'Updated while streaming',
      city: 'Mumbai',
      diet: 'jain',
      allergens: ['dairy'],
      default_budget: 650,
    })
    mockedSendChat.mockImplementation(
      () => new Promise(() => undefined),
    )
    render(<App />)

    await user.type(screen.getByRole('textbox', { name: 'Message Genie' }), 'Find restaurants')
    await user.click(screen.getByRole('button', { name: 'Send message' }))
    expect(screen.getByRole('button', { name: 'Profile' })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Edit Profile' }))
    await user.selectOptions(screen.getByLabelText('Delivery location'), 'Mumbai')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Profile updated successfully.')).toBeInTheDocument()
  })

  it('keeps mobile navigation and profile accessible', async () => {
    const user = userEvent.setup()
    startWithSession()
    window.innerWidth = 390
    render(<App />)

    const openMenu = document.querySelector<HTMLButtonElement>('.mobile-menu')
    expect(openMenu).not.toBeNull()
    await user.click(openMenu!)
    expect(screen.getByRole('button', { name: 'Profile' })).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile' })).toBeInTheDocument()
  })

  it('returns to the session screen when the backend rejects an expired token', async () => {
    startWithSession()
    mockedGetCart.mockRejectedValue(new ApiError('Token expired', 401))
    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Your session expired')
    expect(screen.getByRole('heading', { name: 'Let’s get you started' })).toBeInTheDocument()
    expect(sessionStorage.getItem('twiggy.session')).toBeNull()
  })

  it('sends chat through the agent API and refreshes the real cart', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedSendChat.mockResolvedValue({
      conversation_id: 'conversation-1',
      response: 'Here are vegetarian options.',
    })
    mockedGetHistory.mockResolvedValue(history([
      userMessage('u-1', 'Find vegetarian restaurants'),
      toolMessage('t-1', 'search_restaurants', [{ id: 'r-1' }]),
      assistantMessage('a-1', 'Here are vegetarian options.'),
    ]))
    render(<App />)
    const input = screen.getByRole('textbox', { name: 'Message Genie' })
    await user.type(input, 'Find vegetarian restaurants')
    await user.click(screen.getByRole('button', { name: 'Send message' }))

    expect(await screen.findByText('Here are vegetarian options.')).toBeInTheDocument()
    expect(screen.getByLabelText('Tool execution trace')).toHaveTextContent('Searching restaurants')
    expect(mockedSendChat).toHaveBeenCalledWith(
      'test-token',
      'Find vegetarian restaurants',
      null,
      expect.any(Object),
    )
    expect(mockedGetCart).toHaveBeenCalledTimes(2)
  })

  it('loads a previous conversation from the conversation list', async () => {
    const user = userEvent.setup()
    startWithSession()
    sessionStorage.setItem('twiggy.conversations', JSON.stringify(['conversation-1']))
    mockedGetHistory.mockResolvedValue(history([
      userMessage('u-1', 'Show my old chat'),
      assistantMessage('a-1', 'Your previous conversation is here.'),
    ]))
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Recent conversation' }))
    expect(await screen.findByText('Your previous conversation is here.')).toBeInTheDocument()
    expect(mockedGetHistory).toHaveBeenCalledWith('test-token', 'conversation-1')
  })

  it('renders backend cart values and sends quantity and removal changes to the API', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedUpdateItem.mockResolvedValue({
      ...cart,
      items: [{ ...cart.items[0], quantity: 2, line_total: 360 }],
      total_amount: 360,
    })
    mockedRemoveItem.mockResolvedValue({ ...cart, items: [], total_amount: 0 })
    render(<App />)

    expect(await screen.findByText('Masala dosa')).toBeInTheDocument()
    expect(screen.getAllByText('₹180').length).toBeGreaterThan(0)
    await user.click(screen.getByRole('button', { name: 'Increase Masala dosa quantity' }))
    await waitFor(() => expect(mockedUpdateItem).toHaveBeenCalledWith('test-token', 'item-1', 2))
    expect(screen.getAllByText('₹360').length).toBeGreaterThan(0)
    await user.click(screen.getByRole('button', { name: 'Remove Masala dosa' }))
    await waitFor(() => expect(mockedRemoveItem).toHaveBeenCalledWith('test-token', 'item-1'))
    expect(await screen.findByText('Your cart is taking a little break')).toBeInTheDocument()
  })

  it('clears the cart through the agent request', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedSendChat.mockResolvedValue({
      conversation_id: 'conversation-1',
      response: 'Your cart was cleared.',
      trace: [],
    })
    render(<App />)

    await screen.findByText('Masala dosa')
    await user.click(screen.getByRole('button', { name: 'Clear cart' }))
    await waitFor(() => expect(mockedSendChat).toHaveBeenCalledWith(
      'test-token',
      'Clear my cart.',
      null,
      expect.any(Object),
    ))
  })

  it('refreshes the live cart as soon as the removal tool completes', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedSendChat.mockImplementation(async (_token, _message, _conversation, callbacks) => {
      callbacks?.onEvent?.('tool_completed', {
        tool_name: 'remove_from_cart',
        tool_call_id: 'remove-call-1',
        summary: 'Cart updated',
      })
      return {
        conversation_id: 'conversation-1',
        response: 'The cart has been updated.',
        trace: [],
      }
    })
    render(<App />)
    await user.type(screen.getByRole('textbox', { name: 'Message Genie' }), 'Remove dosa')
    await user.click(screen.getByRole('button', { name: 'Send message' }))

    await waitFor(() => expect(mockedGetCart).toHaveBeenCalledTimes(3))
  })

  it('loads order history, shows its details and tracks with the underlying order ID', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedGetOrderHistory.mockResolvedValue(orderHistory)
    mockedSendChat.mockResolvedValue({
      conversation_id: 'conversation-1',
      response: 'Your order is currently placed.',
      trace: [],
    })
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Order history' }))
    const historyPanel = await screen.findByRole('complementary', { name: 'Order history' })
    expect(within(historyPanel).getByText('Green Leaf Kitchen')).toBeInTheDocument()
    expect(within(historyPanel).getByText('Order #12345678')).toBeInTheDocument()
    expect(within(historyPanel).getByText('Estimated delivery: about 35 min')).toBeInTheDocument()
    expect(mockedGetOrderHistory).toHaveBeenCalledWith('test-token', { limit: 10 })

    await user.click(within(historyPanel).getByRole('button', { name: 'Track order' }))
    await waitFor(() => expect(mockedSendChat).toHaveBeenCalledWith(
      'test-token',
      'Track order 12345678-aaaa-bbbb-cccc-123456789abc.',
      null,
      expect.any(Object),
    ))
  })

  it('supports loading more order history and displays the empty state', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedGetOrderHistory
      .mockResolvedValueOnce(orderHistory)
      .mockResolvedValueOnce({ ...orderHistory, limit: 20, has_more: false })
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Order history' }))
    await user.click(await screen.findByRole('button', { name: /Load more/ }))
    await waitFor(() => expect(mockedGetOrderHistory).toHaveBeenLastCalledWith(
      'test-token',
      { limit: 20 },
    ))

    mockedGetOrderHistory.mockResolvedValueOnce({
      orders: [],
      limit: 10,
      has_more: false,
    })
    await user.click(screen.getByRole('button', { name: 'Close order history' }))
    await user.click(screen.getByRole('button', { name: 'Order history' }))
    expect(await screen.findByText('No previous orders yet')).toBeInTheDocument()
  })

  it('shows order history errors with a retry action', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedGetOrderHistory.mockRejectedValueOnce(new Error('History unavailable'))
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'Order history' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('History unavailable')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('requires a separate confirmation turn after preview and then displays order tracking', async () => {
    const user = userEvent.setup()
    startWithSession()
    mockedSendChat
      .mockResolvedValueOnce({ conversation_id: 'conversation-1', response: 'Please review the order.' })
      .mockResolvedValueOnce({ conversation_id: 'conversation-1', response: 'Your order is placed.' })
    mockedGetHistory
      .mockResolvedValueOnce(history([
        userMessage('u-1', 'Place my order'),
        toolMessage('t-1', 'preview_order', preview),
        assistantMessage('a-1', 'Please review the order.'),
      ]))
      .mockResolvedValueOnce(history([
        userMessage('u-1', 'Place my order'),
        toolMessage('t-1', 'preview_order', preview),
        assistantMessage('a-1', 'Please review the order.'),
        userMessage('u-2', 'Yes, confirm.'),
        toolMessage('t-2', 'place_order', order),
        assistantMessage('a-2', 'Your order is placed.'),
      ]))
    render(<App />)
    await user.type(screen.getByRole('textbox', { name: 'Message Genie' }), 'Place my order')
    await user.click(screen.getByRole('button', { name: 'Send message' }))

    const previewCard = await screen.findByRole('region', { name: 'Order preview' })
    expect(within(previewCard).getByText('Green Leaf Kitchen')).toBeInTheDocument()
    expect(within(previewCard).getByText('About 35 min')).toBeInTheDocument()
    expect(mockedSendChat).toHaveBeenCalledTimes(1)

    await user.click(within(previewCard).getByRole('button', { name: 'Yes, place this order' }))
    expect(await screen.findByText('Your order is placed.')).toBeInTheDocument()
    expect(mockedSendChat).toHaveBeenLastCalledWith(
      'test-token',
      'Yes, confirm.',
      'conversation-1',
      expect.any(Object),
    )
    expect(screen.queryByRole('region', { name: 'Order preview' })).not.toBeInTheDocument()
    const orderCard = screen.getByRole('region', { name: 'Order status' })
    expect(within(orderCard).getByText('Green Leaf Kitchen')).toBeInTheDocument()
    expect(within(orderCard).getByText('PLACED')).toBeInTheDocument()
    expect(within(orderCard).getByText('Order #order-12')).toBeInTheDocument()
    expect(within(orderCard).getByRole('button', {
      name: 'Copy full order ID order-12345678',
    })).toBeInTheDocument()
  })

  it('does not send confirmation for an expired preview and offers a fresh preview instead', async () => {
    const user = userEvent.setup()
    startWithSession()
    const expiredPreview = { ...preview, expires_at: new Date(Date.now() - 1000).toISOString() }
    mockedSendChat.mockResolvedValue({ conversation_id: 'conversation-1', response: 'Preview expired.' })
    mockedGetHistory.mockResolvedValue(history([
      userMessage('u-1', 'Show the total'),
      toolMessage('t-1', 'preview_order', expiredPreview),
      assistantMessage('a-1', 'Review the order preview.'),
    ]))
    render(<App />)
    await user.type(screen.getByRole('textbox', { name: 'Message Genie' }), 'Show the total')
    await user.click(screen.getByRole('button', { name: 'Send message' }))

    const refreshPreview = await screen.findByRole('button', { name: 'Create a fresh preview' })
    await user.click(refreshPreview)
    expect(mockedSendChat).toHaveBeenLastCalledWith(
      'test-token',
      'Please preview my current cart.',
      'conversation-1',
      expect.any(Object),
    )
    expect(mockedSendChat).not.toHaveBeenCalledWith(
      'test-token',
      'Yes, confirm.',
      'conversation-1',
      expect.any(Object),
    )
  })

  it('shows loading feedback and offers to retry a failed chat turn', async () => {
    const user = userEvent.setup()
    startWithSession()
    let rejectChat: (error: Error) => void = () => undefined
    mockedSendChat.mockReturnValue(new Promise((_, reject) => { rejectChat = reject }))
    render(<App />)
    await user.type(screen.getByRole('textbox', { name: 'Message Genie' }), 'Find dinner')
    await user.click(screen.getByRole('button', { name: 'Send message' }))

    expect(screen.getByLabelText('Genie is thinking')).toBeInTheDocument()
    rejectChat(new Error('Temporary network error'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Temporary network error')
    expect(screen.getByRole('button', { name: 'Retry message' })).toBeInTheDocument()
  })
})
