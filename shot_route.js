const { chromium } = require("playwright");
(async () => {
  const [, , out, route, width] = process.argv;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: Number(width || 1360), height: 900 } });
  await page.goto("http://localhost:5173" + route, { waitUntil: "networkidle" });
  await page.waitForTimeout(400);
  await page.screenshot({ path: out, fullPage: true });
  await browser.close();
})();
