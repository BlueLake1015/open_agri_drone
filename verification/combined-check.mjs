/** Check an offline combined trial viewer. Arguments are the file, screenshot and browser package root. */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve,join } from "node:path";
import { pathToFileURL } from "node:url";
const [file,preview,packages]=process.argv.slice(2).map(p=>resolve(p));
const local=createRequire(join(packages,"package.json"));
const engine=local("@sparticuz/chromium");
const browser=await local("playwright").chromium.launch({
 executablePath:await engine.executablePath(),
 args:engine.args.filter(a=>a!=="--disable-web-security"),headless:true
});
try{
 const page=await browser.newPage({viewport:{width:1376,height:900}});
 const errors=[];
 page.on("pageerror",err=>errors.push(err.message));
 await page.goto(pathToFileURL(file).href);
 await page.waitForFunction(()=>document.querySelector("#state").textContent.startsWith("81 / 81"),null,{timeout:60000});
 assert.equal(await page.locator("#part option").count(),81);
 for(const [i,count] of [4,4,4].entries()){
   await page.locator("#focus button").nth(i).click();
   assert.match(await page.textContent("#state"),new RegExp("^"+count+" / 81"));
 }
 for(const [key,term] of [["exit","curve"],["cap","shaft"],["battery","mesh"],["pocket","travel"],["ground","fill"],["edge","Copper"],["wire","straight"],["rail","95%"],["joint","seats"]]){
   await page.selectOption("#study",key);
   const fields=page.locator("#selectors select");
   for(let i=0;i<await fields.count();i++){
     const field=fields.nth(i);
     for(const option of await field.locator("option").allTextContents()){
       await field.selectOption({label:option});
       assert.ok((await page.textContent("#result")).includes(term));
     }
   }
 }
 await page.selectOption("#pair",await page.locator("#pair option").filter({hasText:"3320"}).getAttribute("value"));
 assert.match(await page.textContent("#state"),/^2 \/ 81/);
 await page.locator("#focus button").nth(1).click();
 await page.selectOption("#study","wire");
 await page.click("#wireView");
 assert.match(await page.textContent("#state"),/^8 \/ 81/);
 await page.click("#front");
 await page.selectOption("#study","exit");
 await page.click("#wireView");
 await page.waitForFunction(()=>document.querySelector("#result").textContent.includes("curve"));
 await page.screenshot({path:preview});
 await page.setViewportSize({width:390,height:844});
 for(const key of ["exit","cap","battery","pocket","ground","edge","wire","rail","joint"]){
   await page.selectOption("#study",key);
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 assert.deepEqual(errors,[]);
 console.log("Viewer passed");
}finally{await browser.close()}
