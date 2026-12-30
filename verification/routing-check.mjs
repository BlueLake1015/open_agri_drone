/** Browser checks for the two 3320 artwork trials. */
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {join,resolve} from "node:path";
import {pathToFileURL} from "node:url";
const [file,preview,packages]=process.argv.slice(2).map(p=>resolve(p));
const local=createRequire(join(packages,"package.json"));
const engine=local("@sparticuz/chromium");
const browser=await local("playwright").chromium.launch({
 executablePath:await engine.executablePath(),
 args:engine.args.filter(a=>a!=="--disable-web-security"),headless:true
});
try{
 const page=await browser.newPage({viewport:{width:1376,height:1050}});
 const errors=[];
 page.on("pageerror",err=>errors.push(err.message));
 await page.goto(pathToFileURL(file).href);
 await page.waitForSelector("#bars .bar");
 assert.match(await page.textContent("#coverage"),/3.91%/);
 await page.screenshot({path:preview,fullPage:true});
 for(const key of ["inset","linked"]){
   await page.click('[data-v="'+key+'"]');
   assert.match(await page.textContent("#coverage"),key==="inset"?/24.16%/:/3.91%/);
   const views=new Set();
   for(const view of ["bay","link","vias","corner"]){
     await page.click('[data-view="'+view+'"]');
     views.add(await page.evaluate(()=>document.querySelector("canvas").toDataURL()));
   }
   assert.equal(views.size,4);
 }
 await page.selectOption("#thick","1.51");
 assert.match(await page.textContent("#clearance"),/0.224 mm/);
 const n=await page.evaluate(()=>{
   for(const c of data.contacts){
     variant=c.variant;
     for(const [id,key] of [["term","terminals"],["series","series_squares"],["site","doubled"]]){
       $(id).value=c[key];
     }
     update();
     if(!document.querySelector("#res").textContent.startsWith(Number(c.total_squares).toFixed(5)))throw Error("wrong resistance");
     const sum=Array.from(document.querySelectorAll(".bar span"),p=>parseFloat(p.textContent)).reduce((a,b)=>a+b,0);
     if(Math.abs(sum-100)>.026)throw Error("unbalanced contact shares");
   }
   return data.contacts.length;
 });
 assert.equal(n,100);
 await page.setViewportSize({width:390,height:844});
 for(const view of ["bay","link","vias","corner"]){
   await page.click('[data-view="'+view+'"]');
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 assert.deepEqual(errors,[]);
 console.log("Passed desktop and mobile, 4 views, 100 contact states");
}finally{await browser.close()}
