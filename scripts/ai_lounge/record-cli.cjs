// Record the Conciencia CLI demo: live terminal sequence + Mission Control UI cut.
const fs = require('fs')
const path = require('path')
const PW = 'C:/Users/juane/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core'
const { chromium } = require(PW)

const EXE = 'C:/Users/juane/AppData/Local/ms-playwright/chromium-1194/chrome-win/chrome.exe'
const TERM_URL = 'http://127.0.0.1:8766'
const UI_URL = 'http://127.0.0.1:5173'
const OUT = path.resolve(__dirname, '..', '..', 'artifacts', 'ai-lounge-launch', '_raw')
const VDIR = path.join(OUT, 'video-cli')
fs.rmSync(VDIR, { recursive: true, force: true })
fs.mkdirSync(VDIR, { recursive: true })

const creds = JSON.parse(fs.readFileSync(path.join(process.env.TEMP, 'ai-lounge-demo-creds.json'), 'utf8'))

const steps = [
  { cmd: 'conciencia', pause: 2800 },
  { cmd: 'conciencia mission list', pause: 2600 },
  {
    cmd: 'conciencia mission create "Vendor Onboarding — Northline Components" "Screen the new vendor and request approval before onboarding" --type technical-audit',
    pause: 3000,
  },
  { cmd: 'conciencia approvals', pause: 3000 },
  { cmd: 'conciencia economics summary', pause: 2800 },
  { cmd: 'conciencia runtime list', pause: 2000 },
]

;(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true })
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir: VDIR, size: { width: 1920, height: 1080 } },
  })
  const marks = []
  const page = await context.newPage()
  const t0 = Date.now()
  const mark = (label) => marks.push({ label, t: Number(((Date.now() - t0) / 1000).toFixed(2)) })
  mark('recording-start')
  await page.goto(TERM_URL + '/', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1200)
  mark('terminal-ready')
  for (const s of steps) {
    mark('cmd:' + s.cmd.split(' ').slice(0, 3).join(' '))
    await page.evaluate((cmd) => window.runOne(cmd, { typeMs: 26, afterType: 240 }), s.cmd)
    await page.waitForTimeout(s.pause)
  }
  mark('terminal-end')
  const termVideo = page.video()
  await page.close()
  const termPath = await termVideo.path()
  const destTerm = path.join(OUT, 'footage-cli-terminal.webm')
  fs.copyFileSync(termPath, destTerm)

  // ---- UI cut: the mission created from the CLI is in the Mission Control registry
  const loginRes = await fetch('http://127.0.0.1:8000/api/v1/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: creds.username, password: creds.password }),
  })
  const token = (await loginRes.json()).access_token
  const uiPage = await context.newPage()
  const u0 = Date.now()
  const umarks = []
  const umark = (label) => umarks.push({ label, t: Number(((Date.now() - u0) / 1000).toFixed(2)) })
  umark('ui-start')
  await uiPage.addInitScript(t => { try { localStorage.setItem('mc_token', t) } catch (e) {} }, token)
  await uiPage.goto(UI_URL + '/missions', { waitUntil: 'domcontentloaded' })
  await uiPage.waitForTimeout(4200)
  umark('missions-shown')
  await uiPage.waitForTimeout(4200)
  umark('ui-end')
  const uiVideo = uiPage.video()
  await uiPage.close()
  const uiPath = await uiVideo.path()
  const destUi = path.join(OUT, 'footage-cli-ui.webm')
  fs.copyFileSync(uiPath, destUi)

  await context.close()
  await browser.close()
  fs.writeFileSync(path.join(OUT, 'marks-cli.json'), JSON.stringify({
    terminal: { footage: destTerm, marks },
    ui: { footage: destUi, marks: umarks },
  }, null, 2))
  console.log('terminal', destTerm, JSON.stringify(marks))
  console.log('ui', destUi, JSON.stringify(umarks))
})().catch(e => { console.error('ERR', e); process.exit(1) })
