// Capture the four FINAL launch images after stabilization.
// 01 Mission Control overview (web /), 03 Governance & approvals (web /approvals),
// 05 CLI workspace (terminal overview script), 06 CLI mission orchestration.
const fs = require('fs')
const path = require('path')
const PW = 'C:/Users/juane/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core'
const { chromium } = require(PW)

const EXE = 'C:/Users/juane/AppData/Local/ms-playwright/chromium-1194/chrome-win/chrome.exe'
const WEB = 'http://127.0.0.1:5173'
const TERM = 'http://127.0.0.1:8766'
const OUT = path.resolve(__dirname, '..', '..', '..', 'artifacts', 'ai-lounge-launch', 'FINAL_LAUNCH_ASSETS')
fs.mkdirSync(OUT, { recursive: true })

const creds = JSON.parse(fs.readFileSync(path.join(process.env.TEMP, 'ai-lounge-demo-creds.json'), 'utf8'))

;(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true })
  const ctxW = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 })
  const loginRes = await fetch('http://127.0.0.1:8000/api/v1/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: creds.username, password: creds.password }),
  })
  const token = (await loginRes.json()).access_token
  await ctxW.addInitScript(t => { try { localStorage.setItem('mc_token', t) } catch (e) {} }, token)

  async function webShot(route, file) {
    const page = await ctxW.newPage()
    await page.goto(WEB + route, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(6000)
    const txt = await page.evaluate(() => document.body.innerText)
    const bad = /SYSTEM_ERROR|Booting|Cargando/i.test(txt)
    await page.screenshot({ path: path.join(OUT, file) })
    console.log(file, 'loadingStuck=' + bad, 'hasPending=' + /pending|pendiente/i.test(txt))
    await page.close()
  }

  await webShot('/', '01-mission-control-overview.png')
  await webShot('/approvals', '03-governance-approvals.png')

  const ctxT = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 })
  async function termShot(script, file) {
    const page = await ctxT.newPage()
    await page.goto(`${TERM}/?s=${script}`, { waitUntil: 'domcontentloaded' })
    await page.waitForFunction('window.__done === true', null, { timeout: 90000 })
    await page.waitForTimeout(700)
    const m = await page.evaluate(() => {
      const s = document.getElementById('screen')
      return { scrollH: s.scrollHeight, clientH: s.clientHeight }
    })
    await page.screenshot({ path: path.join(OUT, file) })
    console.log(file, JSON.stringify(m), 'overflow=' + (m.scrollH > m.clientH + 2))
    await page.close()
  }
  await termShot('overview', '05-cli-workspace-overview.png')
  await termShot('governance', '06-cli-mission-orchestration.png')

  await browser.close()
})().catch(e => { console.error('ERR', e); process.exit(1) })
