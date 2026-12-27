import { test, expect } from '@playwright/test'

const api = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'

test('allergen and diet restrictions are backend enforced', async ({ request }) => {
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`
  const signup = await request.post(`${api}/api/auth/signup`, {
    data: {
      name: 'Safety Eval',
      email: `safety-${suffix}@example.com`,
      password: 'evaluation-password',
      address: 'Safety address',
      diet: 'veg',
      allergens: [],
      default_budget: 500,
    },
  })
  const token = (await signup.json()).token as string
  const headers = { Authorization: `Bearer ${token}` }

  const previewSafe = await request.post(`${api}/api/orders/preview`, { headers })
  expect(previewSafe.status()).toBe(409)

  await request.patch(`${api}/api/profile`, {
    headers,
    data: { allergens: ['dairy'] },
  })
  const restricted = await request.post(`${api}/api/cart/items`, {
    headers,
    data: { dish_id: 'D0076', quantity: 1 },
  })
  expect(restricted.status()).toBe(409)
  const body = await restricted.json()
  expect(body.details.restricted_allergens).toEqual(['dairy'])
  expect(body.details.nonrestricted_dish_allergens).toEqual(['tree_nut'])

  const nonveg = await request.post(`${api}/api/auth/signup`, {
    data: {
      name: 'Nonveg Eval',
      email: `nonveg-${suffix}@example.com`,
      password: 'evaluation-password',
      address: 'Nonveg address',
      diet: 'nonveg',
      allergens: [],
      default_budget: 500,
    },
  })
  expect(nonveg.ok()).toBeTruthy()
})
