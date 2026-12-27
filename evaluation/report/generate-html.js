const fs = require('node:fs')
const path = require('node:path')

const dir = process.env.TWIGGY_REPORT_DIR || path.resolve(__dirname, '../reports')
const jsonPath = path.join(dir, 'evaluation.json')
if (!fs.existsSync(jsonPath)) {
  console.error(`Missing ${jsonPath}; run Playwright first.`)
  process.exit(1)
}
const report = JSON.parse(fs.readFileSync(jsonPath, 'utf8'))
const rows = report.results.map((result) => `
  <tr>
    <td>${escapeHtml(result.status)}</td>
    <td>${escapeHtml(result.file)}</td>
    <td>${escapeHtml(result.title)}</td>
    <td>${result.duration_ms}</td>
    <td>${escapeHtml(result.error || '')}</td>
  </tr>`).join('')
const html = `<!doctype html><html><head><meta charset="utf-8"><title>Twiggy Genie Evaluation</title>
<style>body{font-family:Arial,sans-serif;margin:2rem}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ddd;padding:.5rem;text-align:left}td:first-child{font-weight:bold}</style></head>
<body><h1>Twiggy Genie Evaluation</h1><p>${escapeHtml(report.generated_at)} — ${report.summary.passed}/${report.summary.total} passed</p>
<table><thead><tr><th>Status</th><th>File</th><th>Test</th><th>Duration ms</th><th>Error</th></tr></thead><tbody>${rows}</tbody></table></body></html>`
fs.writeFileSync(path.join(dir, 'evaluation.html'), html)

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]))
}
