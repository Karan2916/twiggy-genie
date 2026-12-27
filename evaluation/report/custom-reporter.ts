import type {
  Reporter,
  FullConfig,
  Suite,
  TestCase,
  TestResult,
  FullResult,
} from '@playwright/test/reporter'
import fs from 'node:fs'
import path from 'node:path'

export default class EvaluationReporter implements Reporter {
  private results: Array<Record<string, unknown>> = []
  private output = process.env.TWIGGY_REPORT_DIR || path.resolve(__dirname, '../reports')

  onBegin(_config: FullConfig, _suite: Suite) {}

  onTestEnd(test: TestCase, result: TestResult) {
    const attachments = result.attachments
      .filter((attachment) => attachment.name === 'evaluation-data')
      .map((attachment) => {
        try {
          if (attachment.body) return JSON.parse(attachment.body.toString())
          if (attachment.path && fs.existsSync(attachment.path)) {
            return JSON.parse(fs.readFileSync(attachment.path, 'utf8'))
          }
        } catch {
          return undefined
        }
        return undefined
      })
      .filter(Boolean)
    this.results.push({
      title: test.title,
      file: path.relative(process.cwd(), test.location.file),
      status: result.status,
      duration_ms: result.duration,
      evaluation: attachments[0],
      error: result.error?.message ? result.error.message.replace(/Authorization[^\\n]*/gi, '[REDACTED]') : undefined,
      started_at: new Date(result.startTime).toISOString(),
    })
  }

  onEnd(_result: FullResult) {
    fs.mkdirSync(this.output, { recursive: true })
    const report = {
      generated_at: new Date().toISOString(),
      summary: {
        total: this.results.length,
        passed: this.results.filter((item) => item.status === 'passed').length,
        failed: this.results.filter((item) => item.status === 'failed').length,
        skipped: this.results.filter((item) => item.status === 'skipped').length,
      },
      results: this.results,
    }
    fs.writeFileSync(path.join(this.output, 'evaluation.json'), JSON.stringify(report, null, 2))
  }
}
