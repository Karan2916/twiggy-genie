import { test, expect } from '@playwright/test'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import path from 'node:path'

const execFileAsync = promisify(execFile)

test('mocked LLM backend scenarios', async ({}, testInfo) => {
  test.setTimeout(180_000)
  const python = process.env.TWIGGY_PYTHON || 'python'
  const backend = path.resolve(__dirname, '../../../backend')
  const { stdout } = await execFileAsync(python, ['-m', 'pytest', 'tests/test_agent_api.py', '-q'], {
    cwd: backend,
  })
  await testInfo.attach('evaluation-data', {
    body: Buffer.from(JSON.stringify({ expected: 'mocked agent API suite passes', output: stdout.slice(-2000) })),
    contentType: 'application/json',
  })
  expect(stdout).toContain('passed')
})
