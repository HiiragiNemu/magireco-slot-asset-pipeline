// Offline only. Accept an explicit v653 HTML or its current bookmark.
const playwright=require('playwright');
const {pathToFileURL}=require('node:url'), assert=require('node:assert/strict');
const path=require('node:path');
(async()=>{
 const browser=await playwright.chromium.launch({channel:process.env.SLOT_BROWSER || 'chrome',headless:true,args:['--disable-background-networking','--no-first-run','--disable-sync','--mute-audio']});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:840},offline:true}); const errors=[];
 page.on('pageerror',e=>errors.push(String(e)));page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 const local=process.argv[2]||process.env.SLOT_REVIEW_PAGE;
 assert.ok(local && path.isAbsolute(local) && local.endsWith('.html'));
 page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push(req.url())});
 page.setDefaultTimeout(10000);
 await page.goto(pathToFileURL(local).href);
 await page.waitForURL(/v653_20261220/);
 async function ready(){
 await page.waitForFunction(()=>document.querySelector('#screen').readyState>=1 && document.getElementById('warn').textContent==='',null,{timeout:6000});
 }
 await ready();
 assert.equal(await page.locator('#queue button').count(),6);
 assert.ok((await page.locator('#title').textContent()).startsWith('M188'));
 const v=page.locator("#screen"), chosen=async (name)=>{await page.locator('[data-key="'+name+'"]').click();await ready();await v.evaluate(x=>x.pause())};
 const seek=async time=>{await v.evaluate((x,t)=>{x.pause();x.currentTime=t},time);await page.waitForFunction(t=>{const x=document.querySelector("#screen");return !x.seeking && Math.abs(x.currentTime-t)<0.015},time)};
 const track=async lang=>{await page.locator('[data-preview='+lang+']').click();await ready();await page.waitForFunction(l=>{const x=document.querySelector("#screen");return !x.seeking&&Array.from(x.textTracks).some(t=>t.mode==='showing'&&t.language===l&&t.cues.length===42)},lang,{timeout:3500})}
 for (const [key,seconds,points] of [['M188',48,12],['M189',1100/30,10],['M190',6227/30,14],['M191',182,18],['M192',186,18],['M193',60,6]]){
   await chosen(key);
   const [w,h,d]=await v.evaluate(x=>[x.videoWidth,x.videoHeight,x.duration]);
   assert.equal(h,416);assert.equal(w,key==='M193'?40:512);
   assert.ok(Math.abs(d-seconds)<.004);
   assert.equal(await page.locator('#seek button').count(),points);
   assert.equal(await page.locator('#tracks button').count(),0);
   for (let i=0;i<points;i++){
     await page.locator('#seek button').nth(i).click();
     await page.waitForFunction(([k,i])=>{const x=document.querySelector('#screen');
       const target=JSON.parse(document.querySelector('#data').textContent).find(r=>r.key===k).seek[i][0]/30;
       return !x.seeking && Math.abs(x.currentTime-target)<.35},[key,i]);
     await v.evaluate(x=>x.pause());
   }
 }
 console.log('6 seasonal and challenge reels, 78 chapter checks');
 await page.locator('[data-lane=counters]').click();await ready();
 for (const [k,w,h,n,c] of [
  ['M182',160,160,6000,8],['M183',384,216,1540,6],['M184',120,64,600,5],['M118',144,160,1440,12],
  ['M181',144,160,1440,12],['M185',80,96,1200,10],['M186',64,64,660,11],['M187',56,56,1150,10],
  ['U191',384,312,6100,21]]){
  await chosen(k);const [x,y,t]=await v.evaluate(x=>[x.videoWidth,x.videoHeight,x.duration]);
  assert.ok(w===x&&y===h&&Math.abs(n/30-t)<.003);
  assert.equal(await page.locator("#seek button").count(),c);
  assert.equal(await page.locator("#tracks button").count(),0);
 }
 await page.locator("#seek button").filter({hasText:"伊芙 · 新补开场"}).click();
 await page.waitForFunction(()=>Math.abs(document.querySelector("#screen").currentTime-2980/30)<.2);
 await v.evaluate(x=>x.pause());
 await page.locator("#openTails").click();
 const tails=await page.locator('#tailJson').evaluate(x=>JSON.parse(x.textContent));
 assert.equal(tails.length,3);let jumpCount=0;
 for(const [i,t] of tails.entries()){
   await page.locator("#pickTail").selectOption({index:i});
   await page.waitForFunction(()=>document.querySelector("#endTrack").readyState>=1);
   assert.equal(await page.locator('#tailJumps button').count(),t.jumps.length);
   for(const [j,[,a]] of t.jumps.entries()){
     await page.locator('#tailJumps button').nth(j).click();
     await page.waitForFunction(a=>{let el=document.querySelector("#endTrack");return !el.seeking &&
       el.currentTime>=a-.51&&el.currentTime<a+.08},a);
     await page.waitForFunction(()=>document.querySelector("#endStatus").textContent.includes("已过切点"));
     jumpCount++;
   }
 }
 assert.equal(jumpCount,7);
 await page.locator("#leaveTails").click();
 await page.waitForFunction(()=>!document.querySelector("#endTrack").getAttribute("src"));
 console.log('9 counters, 95 jumps, 3 tail files and 7 voice boundaries verified');
 await page.locator('#bitsOpen').click();
 for(const [kind,count]of [['unbound',41],['glints',22],['tallies',34]]){
   await page.locator('#bitType').selectOption(kind);
   assert.equal(await page.locator('#bitPick option').count(),count);
   for(let i=0;i<count;i++){
     await page.locator('#bitPick').selectOption({index:i});
     await page.waitForFunction(()=>document.querySelector('#bitVideo').readyState>=1);
   }
 }
 await page.locator('#bitsClose').click();
 console.log('97 comparison layers passed');
 await page.locator('[data-lane=vertical]').click();await ready();
 assert.equal(await page.locator("#seek button").count(),7);
 assert.equal(await page.locator("#tracks button").count(),0);
 await page.locator("#seek button").nth(2).click();await page.waitForFunction(()=>document.querySelector("#screen").currentTime>=15.98);
 console.log('M178',await v.evaluate(x=>{x.pause();return [x.videoWidth,x.videoHeight,x.duration,x.currentTime]}))
 const av=page.locator('#voice');
 const doc=await page.locator('#voiceJson').evaluate(x=>JSON.parse(x.textContent));assert.equal(doc.length,17);
 await page.locator('#listening').click();
 const vr=async()=>await page.waitForFunction(()=>document.querySelector("#voice").readyState>=1 && !document.querySelector("#voiceWarn").textContent,null,{timeout:5000});
 await vr();
 for(const width of [390,1280]){
  await page.setViewportSize({width,height:820});
  assert.ok(await page.locator('#listen').evaluate(x=>x.scrollWidth<=x.clientWidth+1));
 }
 let checked=0;
 for(const [i,t] of doc.entries()){
   await page.locator('#voicePick').selectOption({index:i}); await vr();
   const n=await av.evaluate(v=>v.duration);assert.ok(n>0&&n<14);
   assert.equal(await page.locator('#voiceEvent option').count(),t.variants.length);
   for(const [j,z] of t.variants.entries()){
     if(j){
       const state=()=>av.evaluate(v=>[v.currentSrc,v.currentTime,v.paused]);
       const before=await state();
       await page.locator('#voiceEvent').selectOption({index:j});
       assert.deepEqual(await state(),before);
     }
     assert.equal(await page.locator('#listenCue button').count(),z.pages.length);
     for(const [k,[frame,ja,zh]] of z.pages.entries()){
       assert.ok(n>frame/30);
       await av.evaluate((x,t)=>{x.pause();x.currentTime=t},frame/30+.02);
       await page.waitForFunction(k=>{const x=document.querySelector('#voice');return !x.seeking && document.querySelectorAll('#listenCue button')[k].getAttribute('aria-current')==='true'},k,{timeout:3000});
       assert.equal(await page.locator('#listenCue button[aria-current=true]').count(),1);
       assert.deepEqual(await page.locator('#listenCue button[aria-current=true] span').allTextContents(),[ja,zh]);checked++;
     }
   }
 }
 assert.equal(checked,39);
 await page.locator('#voicePick').selectOption({index:0});await vr();
 await page.locator('#voiceAuto').check();await av.evaluate(v=>{v.currentTime=v.duration-.25;return v.play()});await page.waitForFunction(()=>document.querySelector('#voicePick').selectedIndex===1,null,{timeout:4500});await vr();
 await page.keyboard.press('Escape');await page.waitForFunction(()=>!document.querySelector('#voice').getAttribute('src'));assert.ok(await av.evaluate(v=>v.paused));
 console.log("source listening: 17 audios, 19 variants, 39 pages, next and close");
 await page.locator('#bitsOpen').click();await page.locator('#bitType').selectOption('sideLabels');
 assert.equal(await page.locator('#bitPick option').count(),2);
 for(const i of [0,1]){
  await page.locator('#bitPick').selectOption({index:i});
  await page.waitForFunction(()=>document.querySelector("#bitVideo").readyState>=1);
  assert.ok((await page.locator('#bitName').innerText()).includes('ac7210_sub_00'+(i+1)));
 }
 await page.locator('#bitsClose').click();
 for(const [key,seconds,count] of [['M178',56,7],['M179',20,4],['M116',605/30,4],['U197',1540/30,8],['M180',18,3]]){
    await chosen(key);const data=await v.evaluate(x=>[x.videoWidth,x.videoHeight,x.duration]);assert.equal(data[0],192);assert.equal(data[1],320);assert.ok(Math.abs(data[2]-seconds)<.005);
    assert.equal(await page.locator('#seek button').count(),count);
    assert.equal(await page.locator('#tracks button').count(),0);
 }
 console.log("5 vertical reels passed")
 await page.locator('[data-lane=overlay]').click();await ready();assert.equal(await page.locator('#queue button').count(),1);
 await page.locator('[data-lane=films]').click();await chosen('05');
 assert.equal(await page.locator("#tracks button").count(),5);assert.equal(await page.locator("#seek button").count(),5);
 await seek(36.65);
 for (const lc of ['zh','ja','zh']){
    await track(lc);
    assert.ok(await v.evaluate(x=>x.currentSrc.endsWith('__none.mp4')&&Math.abs(x.currentTime-36.65)<0.02));
    const s=await v.evaluate(x=>{const a=Array.from(x.textTracks).filter(t=>t.mode==="showing");return [a.length,a[0].cues.length,a[0].activeCues[0]?.text]});
    console.log(lc,s);assert.deepEqual(s,[1,42,lc==='zh'?'那个被你抛弃的人，':'あなたが捨てたあの人を']);
    assert.ok(await page.locator("#trialMode").isVisible())
 }
 const cues=await page.evaluate(()=>JSON.parse(document.getElementById("continuous").textContent));
 for(const i of [9,16,18,25,36]){
   const [first,end,txt]=cues[i];assert.equal(end,cues[i+1][0]);
   for (const [offset,line] of [[-.5,txt],[.5,cues[i+1][2]]]){
     await seek((end+offset)/30);
     const current=await v.evaluate(x=>Array.from(x.textTracks).flatMap(t=>Array.from(t.activeCues||[]).map(c=>c.text)));
     assert.deepEqual(current,[line]);
   }
 }
 console.log("5 consecutive transitions verified")
 for(const width of [390,1280]){
 await page.setViewportSize({width,height:820});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width)}
 await page.locator('#tracks button').nth(2).click();await ready();
 assert.equal(await page.locator('#trialMode').isVisible(),false);assert.equal(await v.evaluate(x=>Array.from(x.textTracks).some(t=>t.mode==='showing')),false);
 await track('ja');await page.locator('#tracks button').nth(0).click();await ready();
 assert.ok(await v.evaluate(x=>x.currentSrc.endsWith('__zh.mp4')&&!Array.from(x.textTracks).some(t=>t.mode==='showing')));
 await track('zh');await chosen('07');assert.equal(await page.locator('#tracks button').count(),3);
 assert.equal(await v.evaluate(x=>Array.from(x.textTracks).some(t=>t.mode==='showing')),false);
 for(const [lane,count] of [['round',21],['vertical',5],['material',152],['seasons',6],['recent',15],['counters',9],['additions',7],['latest',13],['side',2],['trial',1],['films',8],['jp',5]]){
    await page.locator('[data-lane='+lane+']').click();await ready();assert.equal(await page.locator('#queue button').count(),count);
 }
 await page.locator('[data-lane=round]').click();await ready();
 await page.locator('#auto').check();await v.evaluate(x=>{x.currentTime=x.duration-.22;return x.play()});
 await page.waitForFunction(()=>document.querySelector("#title").textContent.startsWith("M179"),null,{timeout:4000});
 await ready();await v.evaluate(x=>x.pause());
 console.log("M178 -> M179");
 const stats=await page.evaluate(async()=>{
 const data=JSON.parse(document.getElementById('data').textContent);
 const bad=[];let cnt=0;
 for(const x of data)for(const link of Object.values(x.links)){
 const test=document.createElement('video');test.muted=true;test.preload='metadata';
 const ok=await new Promise(resolve=>{
    const timeout=setTimeout(()=>resolve(false),5000);
    test.onloadedmetadata=()=>{clearTimeout(timeout);resolve(true)};
    test.onerror=()=>{clearTimeout(timeout);resolve(false)};
    test.src=link;
 });
 if(!ok||test.videoWidth+'x'+test.videoHeight!==x.dims.replace('×','x')||Math.abs(test.duration-x.duration.split(':').reduce((prev,v)=>prev*60+Number(v),0))>0.08)bad.push([x.key,link,test.duration,x.duration]);
 test.removeAttribute("src");test.load();cnt++;
 }
 return {bad,count:cnt};
 });
 console.log('all metadata',stats.count,'mismatches',stats.bad.length,stats.bad.slice(0,2));assert.equal(stats.count,179);assert.equal(stats.bad.length,0);
 await page.locator("[data-lane=new]").click();await ready(); for(const width of [1280,390]){await page.setViewportSize({width,height:820});const result=await page.evaluate(()=>document.documentElement.scrollWidth);console.log('layout',width,result);assert.equal(width,result)}
 console.log('console',errors.slice(0,3));assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1;});
