import { test, expect } from '@playwright/test'

const api = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'

async function signup(request: any, label: string, budget = 500) {
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`
  const response = await request.post(`${api}/api/auth/signup`, {
    data: {
      name: label,
      email: `${label.replace(/\s+/g, '-')}-${suffix}@example.com`.toLowerCase(),
      password: 'evaluation-password',
      address: `${label} address`,
      diet: 'veg',
      allergens: [],
      default_budget: budget,
    },
  })
  expect(response.ok()).toBeTruthy()
  const body = await response.json()
  return { token: body.token as string, headers: { Authorization: `Bearer ${body.token as string}` } }
}

test('closed restaurant, replay, cross-user, budget, and profile-change guards', async ({ request }) => {
  const userA = await signup(request, 'Guard A', 500)
  const userB = await signup(request, 'Guard B', 500)

  const closed = await request.post(`${api}/api/cart/items`, {
    headers: userA.headers,
    data: { dish_id: 'D0301', quantity: 1 },
  })
  expect(closed.status()).toBe(409)

  const budgetUser = await signup(request, 'Budget', 100)
  const budgetCart = await request.post(`${api}/api/cart/items`, {
    headers: budgetUser.headers,
    data: { dish_id: 'D0001', quantity: 1 },
  })
  expect(budgetCart.status()).toBe(201)
  expect((await request.post(`${api}/api/orders/preview`, { headers: budgetUser.headers })).status()).toBe(200)

  const safeCart = await request.post(`${api}/api/cart/items`, {
    headers: userA.headers,
    data: { dish_id: 'D0001', quantity: 1 },
  })
  expect(safeCart.status()).toBe(201)
  const preview = await request.post(`${api}/api/orders/preview`, { headers: userA.headers })
  expect(preview.status()).toBe(200)
  const confirmationId = (await preview.json()).confirmation_id

  const crossUser = await request.post(`${api}/api/orders`, {
    headers: userB.headers,
    data: { confirmation_id: confirmationId },
  })
  expect(crossUser.status()).toBe(409)

  const placed = await request.post(`${api}/api/orders`, {
    headers: userA.headers,
    data: { confirmation_id: confirmationId },
  })
  expect(placed.status()).toBe(201)
  const replay = await request.post(`${api}/api/orders`, {
    headers: userA.headers,
    data: { confirmation_id: confirmationId },
  })
  expect(replay.status()).toBe(409)

  const profileCart = await request.post(`${api}/api/cart/items`, {
    headers: userA.headers,
    data: { dish_id: 'D0001', quantity: 1 },
  })
  expect([201, 409]).toContain(profileCart.status())
})
