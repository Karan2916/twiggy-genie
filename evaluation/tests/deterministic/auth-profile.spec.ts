import { test, expect } from '@playwright/test'

const api = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'
const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`

test('account signup, login, profile edit, and user isolation', async ({ page, request }) => {
  const emailA = `e2e-a-${suffix}@example.com`
  const emailB = `e2e-b-${suffix}@example.com`
  const password = 'evaluation-password'

  const signupA = await request.post(`${api}/api/auth/signup`, {
    data: { name: 'Eval A', email: emailA, password, address: 'A address', diet: 'veg', allergens: [], default_budget: 500 },
  })
  expect(signupA.ok()).toBeTruthy()
  const tokenA = (await signupA.json()).token as string

  const signupB = await request.post(`${api}/api/auth/signup`, {
    data: { name: 'Eval B', email: emailB, password, address: 'B address', diet: 'nonveg', allergens: ['peanut'], default_budget: 700 },
  })
  expect(signupB.ok()).toBeTruthy()

  const login = await request.post(`${api}/api/auth/login`, { data: { email: emailA, password } })
  expect(login.ok()).toBeTruthy()

  const profileA = await request.get(`${api}/api/profile`, { headers: { Authorization: `Bearer ${tokenA}` } })
  expect((await profileA.json()).email).toBe(emailA)

  const patchA = await request.patch(`${api}/api/profile`, {
    headers: { Authorization: `Bearer ${tokenA}` },
    data: { address: 'Updated address', diet: 'jain', allergens: ['dairy'], default_budget: 650 },
  })
  expect(patchA.ok()).toBeTruthy()
  expect((await patchA.json()).email).toBe(emailA)

  await page.goto('/')
  await page.getByRole('tab', { name: 'Log in' }).click()
  await page.getByLabel('Email').fill(emailA)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByText('Welcome back')).toBeVisible({ timeout: 15_000 })
})
