// 执行器侧地址探测：用无头浏览器打开被测地址，回报「能不能用」而不只是「通不通」。
// 用法：node scripts/probe-url.mjs <url> [proxy]
// 输出一行 JSON：{ ok, status, title, bodyLen, finalUrl, error }
import { chromium } from 'playwright';

const [url, proxy] = process.argv.slice(2);

const out = { ok: false, status: null, title: '', bodyLen: 0, finalUrl: url, error: null };
let browser;
try {
  browser = await chromium.launch({
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
  const context = await browser.newContext({
    proxy: proxy ? { server: proxy } : undefined,
    ignoreHTTPSErrors: true,
    viewport: { width: 1280, height: 720 },
  });
  const page = await context.newPage();
  // 内网门户首屏可能要十几秒（见过 35MB 的前端包），按慢页面给预算
  const response = await page.goto(url, { waitUntil: 'load', timeout: 25000 });
  // 给 SPA 一点时间把首屏渲染出来，否则会把「正在加载」误判成可用
  await page.waitForTimeout(1000);
  out.status = response ? response.status() : null;
  out.title = (await page.title()).slice(0, 300);
  out.bodyLen = await page.evaluate(
    () => (document.body?.innerText ?? '').trim().length,
  );
  out.finalUrl = page.url();
  out.ok = true;
} catch (err) {
  out.error = String(err?.message ?? err).slice(0, 380);
} finally {
  if (browser) await browser.close();
}
console.log(JSON.stringify(out));