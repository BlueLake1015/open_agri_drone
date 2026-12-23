/** Check the offline battery bay editor, then rebuild a custom recipe with project Python. */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";

const [html, out, packages] = process.argv.slice(2).map(p => resolve(p));
const local = createRequire(join(packages, "package.json"));
const { chromium } = local("playwright");
const engine = local("@sparticuz/chromium");
mkdirSync(out);
const browser = await chromium.launch({
    executablePath: await engine.executablePath(),
    args: engine.args.filter(a => a !== "--disable-web-security"),
    headless: true
});
const recipe = join(out, "edited.json");
try {
    const page = await browser.newPage({viewport: {width: 1250, height: 940}});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(pathToFileURL(html).href);
    assert.equal(await page.locator("#presets option").count(), 20);
    await page.screenshot({path: join(out, "desktop.png"), fullPage: true});
    let hits = 0;
    for (let i = 0; i < 19; i++) {
        await page.selectOption("#presets", String(i));
        if (await page.locator("output[data-alert]").count()) hits++;
        assert.equal(await page.locator("#trial polygon").count(), 3);
    }
    assert.equal(hits, 6);
    await page.click("#reset");
    await page.fill("#tab_width_mm", "35");
    assert.match(await page.innerText("#result"), /Untested/);
    await page.fill("#floor_mm", "0");
    assert.equal(await page.locator("#trial polygon").count(), 0);
    await page.fill("#floor_mm", "2");
    const dl = page.waitForEvent("download");
    await page.click("button[type=submit]");
    await (await dl).saveAs(recipe);
    assert.equal(JSON.parse(readFileSync(recipe, "utf8")).tab_width_mm, 35);
    await page.setViewportSize({width: 390, height: 844});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({path: join(out, "mobile.png"), fullPage: true});
    assert.deepEqual(errors, []);
} finally {
    await browser.close();
}
execFileSync("python", ["-m", "quiver.battery_bay", "--parts-only", "--recipe", recipe,
    "--output", join(out, "cad")], {stdio: "inherit"});
