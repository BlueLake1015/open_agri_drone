/** Check all selectors against the saved solver outputs, including on mobile. */
import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";

const [html, out, packages, csv] = process.argv.slice(2).map(p => resolve(p));
const local = createRequire(join(packages, "package.json"));
const { chromium } = local("playwright");
const engine = local("@sparticuz/chromium");
const [fields, ...records] = readFileSync(csv, "utf8").trim().split(/\r?\n/).map(x => x.split(","));
const rows = records.map(values => Object.fromEntries(fields.map((f,i)=>[f,values[i]])));
assert.equal(rows.length, 384);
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
    await page.screenshot({path: join(out, "desktop.png"), fullPage: true});
    for (const load of ["tab","floor"]) {
        await page.selectOption("#load", load);
        for (const ratio of ["0.1","1","10"]) {
            await page.selectOption("#ratio",ratio);
            for (const contact of ["rim","wall"]) {
                await page.selectOption("#contact",contact);
                const cases = rows.filter(r=>r.load===load && r.ratio===ratio && r.contact===contact);
                for (const scope of ["total_mm_per_n","mm_per_n"]) {
                    await page.selectOption("#scope",scope);
                    const values = await page.locator("#levels td:not(:first-child)").allTextContents();
                    const expected = cases.filter(r=>r.order==="2").map(r=>(+r[scope]).toFixed(4));
                    assert.deepEqual(values,expected);
                    assert.equal(await page.locator("#order tr").count(),4);
                    assert.doesNotMatch(await page.innerText("body"),/undefined|Infinity|NaN/);
                }
            }
        }
    }
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({path:join(out,"mobile.png"),fullPage:true});
    assert.deepEqual(errors,[]);
    console.log("24 selector combinations matched solver CSV");
} finally {
    await browser.close();
}
