// Headless check that every console view fits one laptop frame with no page scroll.
// Needs the server and the console running, and Node with puppeteer-core:
//   npm install --no-save puppeteer-core            (then set CHROME to Chrome's path on a Mac)
//   CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" node scripts/check_frame.mjs
// On Linux, @sparticuz/chromium can stand in for Chrome. Screenshots go to logs/frame-*.png.
import puppeteer from "puppeteer-core";

let executablePath = process.env.CHROME;
let args = [];
if (!executablePath) {
  const chromium = (await import("@sparticuz/chromium")).default;
  executablePath = await chromium.executablePath();
  args = chromium.args;
}
const base = process.env.CONSOLE || "http://127.0.0.1:8766/";
const sizes = [[1100, 680], [1440, 800], [1500, 850]];
const views = [["chat"], ["alone"], ["mem", "lanes"], ["mem", "appr"], ["mem", "map"], ["hood"], ["agents"],
  ["how", "parts"], ["how", "policy"], ["how", "tools"], ["how", "tests"]];
const browser = await puppeteer.launch({executablePath, args: [...args, "--no-proxy-server"], headless: true});
let bad = 0;
for (const [w, h] of sizes) {
  const page = await browser.newPage();
  await page.setViewport({width: w, height: h});
  await page.goto(base, {waitUntil: "networkidle0"});
  for (const [view, sub] of views) {
    await page.evaluate((view, sub) => {
      document.querySelector(`[data-view="${view}"]`).click();
      const s = sub && (document.querySelector(`[data-sub="${sub}"]`) || document.querySelector(`[data-hsub="${sub}"]`));
      if (s) s.click();
    }, view, sub);
    await new Promise(r => setTimeout(r, 500));
    const m = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight]);
    const ok = m[0] <= w && m[1] <= h;
    if (!ok) bad += 1;
    await page.screenshot({path: `logs/frame-${view}${sub ? "-" + sub : ""}-${w}x${h}.png`});
    console.log(`${ok ? "fits     " : "SCROLLS  "} ${w}x${h} ${view}${sub ? " / " + sub : ""}: page ${m[0]}x${m[1]}`);
  }
  await page.close();
}
await browser.close();
process.exit(bad ? 1 : 0);
