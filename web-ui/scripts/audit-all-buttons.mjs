// 后台全按钮巡检：在隔离 mock 环境里遍历所有路由，点击每个可见可用按钮，
// 记录 JS 异常、空白页、HTTP 失败、外部请求与下载/弹窗，输出 JSON 报告。
//
// 与 e2e/interaction.spec.ts 的区别：interaction 只点安全的本地状态按钮并进 CI；
// 本脚本用于人工深度验收，会真的触发保存/运行/清空/导出等按钮，所以必须只在
// EASY_TDX_E2E_MOCK=1 + 临时 EASY_TDX_CONFIG_DIR 下运行，且会拦截所有外部网络。

import fs from 'node:fs'
import path from 'node:path'

import { chromium } from '@playwright/test'

const BASE = process.env.AUDIT_BASE_URL ?? 'http://127.0.0.1:8011'
const OUT = process.env.AUDIT_REPORT ?? path.resolve('e2e/.audit/all-buttons-report.json')
const SETTLE_MS = Number(process.env.AUDIT_SETTLE_MS ?? 250)
const MAX_PER_ROUTE = Number(process.env.AUDIT_MAX_PER_ROUTE ?? 120)
const CLICK_TIMEOUT = Number(process.env.AUDIT_CLICK_TIMEOUT ?? 5000)
const VIEWPORT_WIDTH = Number(process.env.AUDIT_VIEWPORT_WIDTH ?? 1440)
const VIEWPORT_HEIGHT = Number(process.env.AUDIT_VIEWPORT_HEIGHT ?? 900)
const MARKET = (process.env.AUDIT_MARKET ?? '').toUpperCase()
const MARKET_LABELS = { A: 'A股', HK: '港股', US: '美股' }

const ALL_ROUTES = [
  '/', '/industries', '/concepts', '/hotspots', '/styles', '/calendar',
  '/watchlist', '/limitup', '/sentiment', '/backtest', '/portfolio',
  '/optimize', '/compare', '/strategies', '/strategy-types', '/signals',
  '/settings', '/index-settings', '/indicator-settings', '/custom-indicators',
  '/push', '/llm', '/ai-history', '/ccpm', '/us-options', '/us-radar',
]
const ROUTES = process.env.AUDIT_ROUTES
  ? process.env.AUDIT_ROUTES.split(',').map((r) => r.trim()).filter(Boolean)
  : ALL_ROUTES

function hash(text) {
  let value = 0
  for (const ch of text) value = (value * 31 + ch.charCodeAt(0)) | 0
  return `h${(value >>> 0).toString(36)}`
}

function fingerprint(button) {
  return `${button.path}|${button.text}|${button.title}|${button.aria}|${button.hash}`
}

function dedupe(items) {
  const seen = new Set()
  return items.filter((item) => {
    const key = JSON.stringify(item)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

const browser = await chromium.launch({ headless: true })
const context = await browser.newContext({
  viewport: { width: VIEWPORT_WIDTH, height: VIEWPORT_HEIGHT },
  locale: 'zh-CN',
  acceptDownloads: true,
})

const blocked = []
const clicks = []
const jsErrors = []
const httpFailures = []
const blanks = []
const dialogs = []
const popups = []
const downloads = []
const clickFailures = []
const navClicks = []

await context.route('**/*', async (route) => {
  const request = route.request()
  let url
  try {
    url = new URL(request.url())
  } catch {
    return route.continue()
  }
  if (
    ['http:', 'https:'].includes(url.protocol) &&
    !['127.0.0.1', 'localhost'].includes(url.hostname)
  ) {
    blocked.push({ url: request.url(), method: request.method() })
    return route.abort('blockedbyclient')
  }
  return route.continue()
})

context.on('page', (page) => {
  if (page.url() === 'about:blank') return
  popups.push(page.url())
  page.close().catch(() => {})
})

const page = await context.newPage()

// 长表格/弹窗里的按钮统一先滚动，再直接触发 DOM click。
// 弹窗遮罩会拦 Playwright 的 actionability 检查，但 DOM click 仍会走
// 应用自己的 click 处理逻辑，适合「全按钮巡检」而不是 UI 手势测试。
async function clickByAuditId(id) {
  const locator = page.locator(`button[data-audit-id="${id}"]`)
  await locator.scrollIntoViewIfNeeded({ timeout: 1500 }).catch(() => {})
  await locator.evaluate((element) => {
    if (element instanceof HTMLElement) element.click()
  })
}

page.on('dialog', (dialog) => {
  dialogs.push({ type: dialog.type(), message: dialog.message(), url: page.url() })
  dialog.accept().catch(() => {})
})
page.on('download', (download) => downloads.push({ name: download.suggestedFilename(), url: page.url() }))
page.on('pageerror', (error) => {
  jsErrors.push({ type: 'pageerror', message: error.message.slice(0, 300), url: page.url() })
})
page.on('console', (message) => {
  if (message.type() !== 'error') return
  const text = message.text()
  // 资源 4xx/5xx 由 response 事件单独记录，避免与 console 重复计数。
  if (/failed to load resource|status of 4\d\d|status of 5\d\d|net::|ERR_/i.test(text)) return
  jsErrors.push({ type: 'console', message: text.slice(0, 300), url: page.url() })
})
page.on('response', async (response) => {
  if (response.status() < 400) return
  let body = ''
  if (response.status() < 500) {
    body = await response.text().catch(() => '')
  }
  httpFailures.push({
    status: response.status(),
    url: response.url(),
    route: page.url(),
    body: body.slice(0, 400),
  })
})

fs.mkdirSync(path.dirname(OUT), { recursive: true })

if (MARKET) {
  const label = MARKET_LABELS[MARKET]
  if (!label) throw new Error(`未知 AUDIT_MARKET=${MARKET}，可用 A/HK/US`)
  await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
  await page.waitForTimeout(800)
  await page.locator('.seg-btn').filter({ hasText: label }).first().click({ timeout: CLICK_TIMEOUT })
  await page.waitForTimeout(1200)
  const active = await page.evaluate(
    () => document.querySelector('.seg-btn.active')?.textContent?.trim() ?? '',
  )
  if (active !== label) {
    throw new Error(`市场切换失败：期望 ${label}，实际 ${active || '(空)'}`)
  }
  console.log(`[market] ${label}`)
}

function snapshotReport() {
  return {
    generatedAt: new Date().toISOString(),
    base: BASE,
    market: MARKET || 'default',
    routes: ROUTES,
    summary: {
      routes: ROUTES.length,
      clicks: clicks.length,
      jsErrors: jsErrors.length,
      httpFailures: dedupe(httpFailures).length,
      blanks: blanks.length,
      blockedExternal: dedupe(blocked).length,
      dialogs: dialogs.length,
      popups: popups.length,
      downloads: downloads.length,
      clickFailures: clickFailures.length,
      navClicks: navClicks.length,
    },
    clicks,
    jsErrors: dedupe(jsErrors),
    httpFailures: dedupe(httpFailures),
    blanks,
    blockedExternal: dedupe(blocked),
    dialogs: dedupe(dialogs),
    popups: dedupe(popups),
    downloads: dedupe(downloads),
    clickFailures: dedupe(clickFailures),
    navClicks: dedupe(navClicks),
  }
}

function writeReport() {
  fs.writeFileSync(OUT, `${JSON.stringify(snapshotReport(), null, 2)}\n`)
}

// 左侧导航逐项点击：这些是 RouterLink（不是 <button>），必须单独覆盖。
await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
await page.waitForTimeout(500)
const navLinks = await page.evaluate(() => {
  const links = [...document.querySelectorAll('.side-nav a')]
  return links.map((link, index) => {
    link.setAttribute('data-audit-nav', String(index))
    return {
      id: String(index),
      label: (link.textContent || '').trim(),
      href: link.getAttribute('href') || '',
    }
  })
})
for (const link of navLinks) {
  try {
    await page.locator(`[data-audit-nav="${link.id}"]`).evaluate((element) => {
      if (element instanceof HTMLElement) element.click()
    })
    const expectedPath = new URL(link.href, BASE).pathname
    await page
      .waitForFunction((path) => window.location.pathname === path, expectedPath, { timeout: 1500 })
      .catch(() => {})
    const currentPath = await page.evaluate(() => window.location.pathname)
    navClicks.push({
      market: MARKET || 'default',
      label: link.label,
      href: link.href,
      ok: currentPath === expectedPath,
      currentPath,
    })
  } catch (error) {
    navClicks.push({
      market: MARKET || 'default',
      label: link.label,
      href: link.href,
      ok: false,
      error: String(error).slice(0, 240),
    })
  }
}
await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
await page.waitForTimeout(500)
writeReport()
console.log(`[nav] ${navClicks.filter((n) => n.ok).length}/${navLinks.length}`)

for (const routePath of ROUTES) {
  const tried = new Set()
  let clicksOnRoute = 0
  let stagnant = 0

  try {
    await page.goto(`${BASE}${routePath}`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
    await page.waitForTimeout(700)

    const textLength = await page.evaluate(() => (document.body.innerText || '').length)
    if (textLength < 100) blanks.push({ route: routePath, textLength })

    while (clicksOnRoute < MAX_PER_ROUTE && stagnant < 3) {
      const buttons = await page.evaluate(() => {
        const out = []
        const domPath = (element) => {
          const parts = []
          let current = element
          while (current && current.nodeType === 1 && parts.length < 8) {
            const parent = current.parentElement
            const index = parent ? [...parent.children].indexOf(current) : 0
            parts.unshift(`${current.tagName.toLowerCase()}[${index}]`)
            current = parent
          }
          return parts.join('>')
        }
        document.querySelectorAll('button[data-audit-id]').forEach((button) => {
          button.removeAttribute('data-audit-id')
        })
        document.querySelectorAll('button').forEach((button, index) => {
          const style = getComputedStyle(button)
          const rect = button.getBoundingClientRect()
          if (
            button.disabled ||
            style.display === 'none' ||
            style.visibility === 'hidden' ||
            rect.width === 0 ||
            rect.height === 0
          ) {
            return
          }
          button.setAttribute('data-audit-id', String(index))
          const html = button.outerHTML.replace(/\sdata-audit-id="[^"]*"/, '')
          out.push({
            id: String(index),
            path: domPath(button),
            text: (button.innerText || '').trim().slice(0, 80),
            title: button.getAttribute('title') || '',
            aria: button.getAttribute('aria-label') || '',
            html,
          })
        })
        return out
      })

      const next = buttons.find((button) => !tried.has(fingerprint(button)))
      if (!next) {
        stagnant++
        await page.waitForTimeout(100)
        continue
      }
      stagnant = 0
      const key = fingerprint(next)
      tried.add(key)
      const beforeUrl = page.url()

      try {
        await clickByAuditId(next.id)
        clicks.push({
          route: routePath,
          label: next.text || next.aria || next.title || '(无文案)',
          path: next.path,
        })
        clicksOnRoute++
        await page.waitForTimeout(SETTLE_MS)
        // 按钮若触发站内跳转，回到当前路由继续覆盖其余按钮。
        if (page.url() !== beforeUrl) {
          await page.goto(`${BASE}${routePath}`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
          await page.waitForTimeout(400)
        }
      } catch (error) {
        clickFailures.push({
          route: routePath,
          label: next.text || next.aria || next.title || '(无文案)',
          message: String(error).slice(0, 240),
        })
      }
    }
    await page.keyboard.press('Escape').catch(() => {})
  } catch (error) {
    jsErrors.push({ type: 'route', route: routePath, message: String(error).slice(0, 300) })
  }
  writeReport()
  console.log(`[${routePath}] clicks=${clicksOnRoute} total=${clicks.length}`)
}

await browser.close()

writeReport()
console.log(JSON.stringify(snapshotReport().summary, null, 2))
console.log(`report: ${OUT}`)
