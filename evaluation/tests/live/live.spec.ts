import { test, expect } from '@playwright/test'

test('live GPT-4.1 conversation', async ({ page }) => {
  test.skip(process.env.LIVE_LLM !== '1', 'Set LIVE_LLM=1 and configure LLM_API_KEY/LLM_MODEL')
  test.skip(!process.env.LLM_API_KEY || !process.env.LLM_MODEL, 'Live LLM credentials are not configured')
  await page.goto('/')
  await page.getByRole('tab', { name: 'New session' }).click()
  await page.getByRole('button', { name: 'Start my session' }).click()
  await expect(page.getByText(/Diner in/i)).toBeVisible({ timeout: 30_000 })
  await page.getByRole('textbox', { name: 'Message Genie' }).fill('Find vegetarian restaurants in Bengaluru.')
  await page.getByRole('button', { name: 'Send message' }).click()
  await expect(page.getByText(/restaurant|dosa|genie/i).first()).toBeVisible({ timeout: 60_000 })
})
