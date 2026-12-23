/** Browser round trip for a PT3 desktop that includes the stock folder.
 * Arguments are the extracted package, a fresh output directory and a directory
 * containing an installation of Playwright and @sparticuz/chromium.
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";

const [folder, out, packages] = process.argv.slice(2).map(p=>resolve(p));
const local = createRequire(join(packages, "package.json"));
const { chromium } = local("playwright");
const engine = local("@sparticuz/chromium");
mkdirSync(out);
const browser = await chromium.launch({
    executablePath: await engine.executablePath(),
    args: engine.args.filter(a => a !== "--disable-web-security"),
    headless: true
});
const errors = [];
try {
    const page = await browser.newPage({viewport: {width: 1310, height: 900}});
    page.on("pageerror", e => errors.push(e.message));
    const tab = n => page.click('[data-view="' + n + '"]');
    async function download(button, name) {
        const ready = page.waitForEvent("download");
        await page.click(button);
        await (await ready).saveAs(join(out, name));
    }
    await page.goto(pathToFileURL(join(folder, "index.html")).href);
    await page.frameLocator("#preview").locator("#state").filter({hasText: "81 / 81"})
        .waitFor({state: "attached"});
    await tab(1);
    await page.fill("#pad", "0.5");
    await page.fill("#draftName", "review");
    await page.click("#saveDraft");
    await page.reload();
    await tab(1);
    await page.click("#loadDraft");
    assert.equal(await page.inputValue("#pad"), "0.5");
    await download("#generate", "profile.zip");
    // Parse with the same importer used by the local runner. This catches accidental
    // reuse of the mass-groups data key for unrelated simulator metadata.
    execFileSync("python", ["-c", [
        "from pathlib import Path",
        "from quiver.desk_build import unpack",
        "import sys",
        "out=Path(sys.argv[1])",
        "profile=unpack(out/'profile.zip',out/'draft')",
        "assert profile.pads['2313']['circle']['size'][1] == .5"
    ].join("\n"), out], {stdio: "inherit"});
    await tab(3);
    assert.equal(await page.locator("#choose option").count(), 55);
    await tab(9);
    assert.equal(await page.innerText("#count"), "40 / 40 rows");
    const states = await page.evaluate(() => {
        const inputs = [...document.querySelectorAll("#fitControls select")];
        const seen = [];
        function change(i) {
            if (i === inputs.length) {
                inputs[0].dispatchEvent(new Event("change", {bubbles:true}));
                seen.push(document.querySelector("#fitResult").textContent);
            } else {
                for (const option of inputs[i].options) {
                    inputs[i].value = option.value;
                    change(i+1);
                }
            }
        }
        change(0);
        return seen;
    });
    assert.equal(states.length, 48);
    assert(states.every(v => v.includes("of 46 positive")));
    await download("#adapter", "adapter.html");
    assert(readFileSync(join(out,"adapter.html")).equals(readFileSync(join(folder,"adapter.html"))));
    await download("#holes", "editor.html");
    assert(readFileSync(join(out,"editor.html")).equals(readFileSync(join(folder,"hole-editor.html"))));
    await page.goto(pathToFileURL(join(out, "editor.html")).href);
    let count=0;
    for (const id of await page.locator("#part option").evaluateAll(options=>options.map(o=>o.value))) {
        await page.selectOption("#part", id);
        for (const axis of await page.locator("#axis option").evaluateAll(options=>options.map(o=>o.value))) {
            await page.selectOption("#axis", axis);
            count+=await page.locator("#view g").count();
        }
    }
    assert.equal(count,110);
    await page.selectOption("#part","2331");
    await page.selectOption("#feature","Z/3.2/5/1");
    await page.getByLabel("Diameter").fill("3.25");
    await page.click("#edit button");
    await download("#save","2331.json");
    const edit = JSON.parse(readFileSync(join(out,"2331.json"), "utf8"));
    assert.equal(edit.bores["Z/3.2/5/1"].diameter, 3.25);
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors,[]);
    console.log("Verified CAD export, 55 sheets, 48 fit cases and 110 hole features");
} finally {
    await browser.close();
}
