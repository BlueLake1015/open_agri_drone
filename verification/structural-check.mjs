/** Exercise the standalone frame comparison with the offline desktop test packages. */
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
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
try {
    const page = await browser.newPage({viewport: {width: 1150, height: 980}});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(pathToFileURL(html).href);
    assert.match(await page.innerText("#caution"), /last mesh refinement/);
    await page.screenshot({path: join(out, "desktop.png"), fullPage: true});
    for (const load of ["arms", "FR", "floor", "tab", "J9", "J10"]) {
        await page.selectOption("#load", load);
        for (const ratio of ["0.1", "1", "10"]) {
            await page.selectOption("#ratio", ratio);
            for (const level of ["1", "2", "3"]) {
                await page.selectOption("#level", level);
                assert.equal(await page.locator("#bars .bar").count(), 4);
                assert.equal(await page.locator("#stress tr").count(), 6);
                assert.equal(await page.locator("#modes tr").count(), 4);
                assert.doesNotMatch(await page.innerText("body"), /NaN|undefined|Infinity/);
            }
        }
    }
    await page.setViewportSize({width: 390, height: 844});
    for (const [step, overlaps] of [["0", 0], ["0.025", 0], ["0.05", 1], ["0.1", 5]]) {
        await page.selectOption("#amp", step);
        assert.equal(await page.locator("#grid tr.hit").count(), overlaps);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await page.screenshot({path: join(out, "mobile.png"), fullPage: true});
    assert.deepEqual(errors, []);
    console.log("54 model selections and 4 pose groups passed");
} finally {
    await browser.close();
}
