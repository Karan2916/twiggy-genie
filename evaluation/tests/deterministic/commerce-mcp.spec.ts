import { test, expect } from '@playwright/test'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import path from 'node:path'

const execFileAsync = promisify(execFile)
const api = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'
const mcpUrl = process.env.TWIGGY_MCP_URL || `${api}/mcp`
const python = process.env.TWIGGY_PYTHON || 'python'

test('eight MCP tools are exposed and exercised through official MCP client', async ({}, testInfo) => {
  const suffix = `${Date.now()}-${Math.random().toString(16).slice(2)}`
  const signup = await fetch(`${api}/api/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: 'MCP Eval',
      email: `mcp-${suffix}@example.com`,
      password: 'evaluation-password',
      address: 'MCP address',
      diet: 'veg',
      allergens: [],
      default_budget: 500,
    }),
  })
  expect(signup.ok).toBeTruthy()
  const { token } = await signup.json()

  const script = path.resolve(__dirname, '../../mcp_probe.py')
  const { stdout } = await execFileAsync(python, [script, '--url', mcpUrl], {
    env: { ...process.env, TWIGGY_MCP_TOKEN: token, PYTHONPATH: path.resolve(__dirname, '../../../backend/src') },
  })
  const records = JSON.parse(stdout)
  const names = records.find((record: { tool: string }) => record.tool === '__list_tools__')?.names as string[]
  expect(names).toEqual(expect.arrayContaining([
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
  ]))
  for (const tool of ['search_restaurants', 'get_menu', 'add_to_cart', 'view_cart', 'preview_order', 'place_order', 'track_order', 'cancel_order']) {
    expect(records.some((record: { tool: string }) => record.tool === tool)).toBeTruthy()
  }
  await testInfo.attach('evaluation-data', {
    body: Buffer.from(JSON.stringify({
      tool_calls: records.map((record: { tool: string }) => record.tool),
      expected: 'eight tools exposed and invoked',
      outcomes: records,
    })),
    contentType: 'application/json',
  })
})
