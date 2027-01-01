// Capture the four terminal screenshots (05-08) from the live CLI streaming UI.
const fs = require('fs')
const path = require('path')
const PW = 'C:/Users/juane/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core'
const { chromium } = require(PW)

const EXE = 'C:/Users/juane/AppData/Local/ms-playwright/chromium-1194/chrome-win/chrome.exe'
const URL = process.env.TERM_URL || 'http://127.0.0.1:8766'
const OUT = path.resolve(__dirname, '..', '..', 'artifacts', 'ai-lounge-launch')

const targets = [
  { script: 'overview', file: '05-cli-workspace-overview.png' },
  { script: 'orchestration', file: '06-cli-mission-orchestration.png' },
  { script: 'governance', file: '07-cli-governance-approvals.png' },
  { script: 'operations', file: '08-cli-operational-report.png' },
]

;(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true })
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 })
  for (const t of targets) {
    const page = await context.newPage()
    await page.goto(`${URL}/?s=${t.script}`, { waitUntil: 'domcontentloaded' })
    await page.waitForFunction('window.__done === true', null, { timeout: 90000 })
    await page.waitForTimeout(700)
    const m = await page.evaluate(() => {
      const s = document.getElementById('screen')
      return { scrollH: s.scrollHeight, clientH: s.clientHeight, overflow: s.scrollHeight > s.clientHeight + 2 }
    })
    await page.screenshot({ path: path.join(OUT, t.file) })
    console.log(t.file, JSON.stringify(m))
    await page.close()
  }
  await browser.close()
})().catch(e => { console.error('ERR', e); process.exit(1) })
