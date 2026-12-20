// Offline UI regression, v581 archive or --primary v610 current.
const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const path=require('node:path');
const localPage=process.argv[2] || process.env.SLOT_REVIEW_PAGE;
const primary=process.argv.includes('--primary'), n=primary?22:30, start=primary?798:628;
assert.ok(localPage && path.isAbsolute(localPage) && localPage.endsWith('.html'),'expected a local HTML path');
(async()=>{
 const browser=await chromium.launch({channel:process.env.SLOT_BROWSER || 'chrome',headless:true,args:['--disable-background-networking','--mute-audio']});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:840},offline:true});
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push(req.url())});
  page.setDefaultTimeout(15000);
  await page.goto(pathToFileURL(localPage).href);
  const wait=async()=>await page.waitForFunction(()=>{const v=document.querySelector('video');return v.readyState>=2&&!v.seeking&&v.videoWidth===416&&v.videoHeight===232});
  const click=async selector=>{await page.locator(selector).click();await wait()};
  const read=async s=>page.locator(s).innerText();
  try{
  await wait();
  const picks=await page.locator(".pick").evaluateAll(els=>els.map(el=>el.dataset.id));
  assert.equal(picks.length,n);
  const state=()=>page.evaluate(()=>{
    const v=document.querySelector('video');
    return [v.paused,Math.floor(v.currentTime*30+0.00001),v.videoWidth,v.videoHeight,v.currentSrc,
      document.querySelector('#hash').textContent,document.querySelector('#msg').textContent]
  });
  assert.equal((await state())[1],start);
  if(primary){
    assert.match(await read('#caption'),/纯粹的革命/);
    assert.deepEqual(picks.filter(x=>['09','10','11','12','13','14','15','39'].includes(x)),[]);
    assert.ok(picks.includes("21"));
    await click('[data-version="tj"]');
    assert.match(await read("#caption"),/ピュアなレボリューションは/);
    await click('[data-version="zh"]');
    assert.match(await read("#version"),/缺句/);
    for (const q of ["ac7101","ac7107","ac7108","ac7109","STORY7"]){
      await page.fill("#find",q);assert.equal(await page.locator(".pick").count(),0);
    }
    await page.fill("#find","");
    for(const [a,b] of [["08","16"],["38","40"]]){
      await click('[data-id="'+a+'"]');await click('#next');assert.ok((await read("#id")).includes(b));
    }
  }
  const data=await page.locator('#index').textContent().then(JSON.parse);
  assert.equal(data.length,n);
  assert.deepEqual(picks,data.map(g=>g.group));
  const distinct=new Set(), links=new Set();
  let points=0, trial=0, seeks=0;
  for(const g of data){
    await click('[data-id="'+g.group+'"]');
    const stamp=g.group==="07"?start:(g.points[0]?.frame??0);
    for(const key of Object.keys(g.media)){
      await click('[data-version="'+key+'"]');
      const [paused,f,w,h,src,digest,msg]=await state();
      const url=new URL(g.media[key].src,page.url()).href;
      assert.deepEqual([paused,f,w,h,src,digest,msg],[true,stamp,416,232,url,g.media[key].hash,""],g.group+"/"+key);
      distinct.add(src);links.add(digest);
    }
    for(let i=0;i<g.points.length;i++){
      const p=g.points[i];
      await click('.point:nth-child('+(i+1)+')');
      assert.equal((await state())[1],p.frame,g.group+' point');
      points++;
      if(p.kind==="text"){
        for(const [key,lang] of [["tz","zh"],["tj","ja"]]){
          await click('[data-version="'+key+'"]');
          const [paused,f,w,h,url]=await state();
          assert.equal(f,p.frame);
          assert.equal(url,new URL(g.media.none.src,page.url()).href);
          assert.equal(await page.locator('#caption').textContent(),g.tracks[lang][p.page-1][2],g.group+' '+key+' page '+p.page);
          trial++;
        }
      }
      await click('#back');
      assert.equal((await state())[1],p.frame-1);
      await click('#forward');
      assert.equal((await state())[1],p.frame);seeks+=2;
    }
  }
  assert.deepEqual([distinct.size,links.size,points,trial,seeks],primary?[40,40,42,76,84]:[64,64,48,88,96]);
  for(const [key,count] of [["hold",2],["text",primary?6:12],["focus",primary?7:14],["剧情",primary?12:20],["玩法演出",7],["素材",2],["路线",1],["",n]]){
    await page.selectOption("#filter",key);assert.equal(await page.locator(".pick").count(),count)
  }
  await page.fill("#find","ac7206");assert.equal(await page.locator(".pick").count(),1);
  await click(".pick");await page.fill("#find","");
  assert.equal((await state())[1],start);
  // requestVideoFrameCallback reports a submitted frame. The audio-backed
  // currentTime can still be in the preceding tick when Edge pauses.
  await page.evaluate(()=>{
    const v=document.querySelector("video");
    window.presented=[];
    function inspectFrame(_,info){
      window.presented.push(Math.round(info.mediaTime*30));
      if(!v.paused)v.requestVideoFrameCallback(inspectFrame);
    }
    v.addEventListener("playing",()=>v.requestVideoFrameCallback(inspectFrame),{once:true});
  });
  await click("#focus");await page.waitForFunction(()=>!document.querySelector("video").paused);
  await page.waitForFunction(()=>document.querySelector("video").paused);
  const stopped=(await state())[1];
  const frames=await page.evaluate(()=>window.presented);
  console.log("Frame range:",frames[0],frames.at(-1),"paused clock:",stopped);
  const stop=primary?1086:713;
  assert.ok(frames.length>45 && frames[0]>=start-45 && frames[0]<=start-37 &&
            frames.at(-1)>=stop && frames.at(-1)<=stop+8,"unexpected submitted frame interval");
  assert.ok(Math.abs(stopped-frames.at(-1))<=2,"paused clock detached from displayed frame");
  await click("#freeze");assert.equal((await state())[1],start);
  await click("#next");assert.ok((await read("#id")).includes("08"));
  for (const width of [1366,1090,930,768,390]){
   await page.setViewportSize({width,height:792});
   assert.ok(await page.evaluate(()=>document.body.scrollWidth <= innerWidth+1 && document.querySelector('video').getBoundingClientRect().width <= 416.5),"viewport "+width)
  }
  console.log("PASS:",n,"groups,",distinct.size,"media URLs & distinct bindings,",points,"jumps,",trial,"trial captions,",seeks,"frame seeks, 8 filters, search, bounded playback, 5 viewports.");
  }finally{if(errors.length)console.log(errors.slice(0,5))}
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
