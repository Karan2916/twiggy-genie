import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { ApiError } from './services/api'
import type {
  Cart,
  ConversationHistory,
  OrderData,
  OrderPreview,
} from './services/api'

vi.mock('./services/api', async () => {
  const actual = await vi.importActual<typeof import('./services/api')>('./services/api')
  return {
    ...actual,
    createEvaluationSession: vi.fn(),
    getCart: vi.fn(),
    getAccountProfile: vi.fn(),
    updateAccountProfile: vi.fn(),
    getConversationHistory: vi.fn(),
    removeCartItem: vi.fn(),
    sendChatStream: vi.fn(),
    updateCartItem: vi.fn(),
  }
})

import {
  createEvaluationSession,
  getAccountProfile,
  getCart,
  getConversationHistory,
  removeCartItem,
  sendChatStream,
  updateCartItem,
  updateAccountProfile,
} from './services/api'

const mockedCreateSession = vi.mocked(createEvaluationSession)
const mockedGetCart = vi.mocked(getCart)
const mockedGetAccountProfile = vi.mocked(getAccountProfile)
const mockedUpdateAccountProfile = vi.mocked(updateAccountProfile)
const mockedGetHistory = vi.mocked(getConversationHistory)
const mockedRemoveItem = vi.mocked(removeCartItem)
const mockedSendChat = vi.mocked(sendChatStream)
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
}

beforeEach(() => {
  sessionStorage.clear()
  vi.clearAllMocks()
  mockedGetCart.mockResolvedValue(cart)
  mockedGetAccountProfile.mockResolvedValue({
    id: 'user-1',
    name: 'Test Diner',
    email: 'diner@example.com',
    address: '1 Food Street',
    diet: 'veg',
    allergens: ['peanut'],
    default_budget: 500,
  })
})

afterEach(() => cleanup())

describe('Twiggy Genie frontend', () => {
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
      address: '2 New Street',
      diet: 'jain',
      allergens: ['dairy'],
      default_budget: 750,
    })
    render(<App />)

    await user.click(await screen.findByRole('button', { name: 'Profile' }))
    expect(await screen.findByRole('dialog', { name: 'Profile' })).toBeInTheDocument()
    expect(screen.getByText('diner@example.com')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Edit Profile' }))
    const address = screen.getByLabelText('Address')
    await user.clear(address)
    await user.type(address, '2 New Street')
    await user.selectOptions(screen.getByLabelText('Diet preference'), 'jain')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(mockedUpdateAccountProfile).toHaveBeenCalled())
    expect(await screen.findByText('Profile updated successfully.')).toBeInTheDocument()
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
    expect(screen.getByLabelText('Tool execution trace')).toHaveTextContent('search restaurants')
    expect(mockedSendChat).toHaveBeenCalledWith('test-token', 'Find vegetarian restaurants', null)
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
    expect(mockedSendChat).toHaveBeenLastCalledWith('test-token', 'Yes, confirm.', 'conversation-1')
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
    )
    expect(mockedSendChat).not.toHaveBeenCalledWith('test-token', 'Yes, confirm.', 'conversation-1')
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
