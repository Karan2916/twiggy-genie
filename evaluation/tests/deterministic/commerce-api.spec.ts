import { test, expect } from '@playwright/test'

const api = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'

test('restaurant, menu, cart, preview, place, track, cancel state', async ({ request }, testInfo) => {
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`
  const signup = await request.post(`${api}/api/auth/signup`, {
    data: {
      name: 'Commerce Eval',
      email: `commerce-${suffix}@example.com`,
      password: 'evaluation-password',
      address: 'Commerce address',
      diet: 'veg',
      allergens: [],
      default_budget: 500,
    },
  })
  expect(signup.ok()).toBeTruthy()
  const token = (await signup.json()).token as string
  const headers = { Authorization: `Bearer ${token}` }

  const restaurants = await request.get(`${api}/api/restaurants`, { headers })
  expect(restaurants.ok()).toBeTruthy()
  const menu = await request.get(`${api}/api/restaurants/R001/menu`, { headers })
  expect(menu.ok()).toBeTruthy()

  const cart = await request.post(`${api}/api/cart/items`, {
    headers,
    data: { dish_id: 'D0001', quantity: 1 },
  })
  expect(cart.ok()).toBeTruthy()

  const preview = await request.post(`${api}/api/orders/preview`, { headers })
  expect(preview.ok()).toBeTruthy()
  const confirmationId = (await preview.json()).confirmation_id as string

  const placed = await request.post(`${api}/api/orders`, {
    headers,
    data: { confirmation_id: confirmationId },
  })
  expect(placed.ok()).toBeTruthy()
  const orderId = (await placed.json()).id as string

  const tracked = await request.get(`${api}/api/orders/${orderId}`, { headers })
  expect(tracked.ok()).toBeTruthy()
  const cancelled = await request.post(`${api}/api/orders/${orderId}/cancel`, { headers })
  expect(cancelled.ok()).toBeTruthy()
  await testInfo.attach('evaluation-data', {
    body: Buffer.from(JSON.stringify({
      expected: 'restaurant/menu/cart/preview/place/track/cancel',
      outcomes: { restaurants: restaurants.ok(), menu: menu.ok(), cart: cart.ok(), preview: preview.ok(), placed: placed.ok(), tracked: tracked.ok(), cancelled: cancelled.ok(), orderIdPresent: Boolean(orderId) },
    })),
    contentType: 'application/json',
  })
})
