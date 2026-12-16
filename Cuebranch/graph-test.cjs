const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/chromium'});
 try{
 const p=await b.newPage({viewport:{width:1640,height:980}});
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(4000);
 const url='http://127.0.0.1:48609/';
 await p.route(url,r=>r.fulfill({contentType:'text/html',path:path.join(__dirname,'index.html')}));
 await p.goto(url);
 await p.evaluate(()=>{
   const names='Afterglow|Daybreak|First Light|Low Tide|Late Checkout|Signal Path|Soft Focus|Velvet Room|Frost|Waterfall|Mixed Signals|Pacific|Golden|New Order|Seven|Diver|Silver|Same Time|Floating|Echo|Horizon|Dreams|Rumors|Jet Lag|Memory|Fall Away|Sunsets|Outline|Monday|Summer'.split('|');
   const songs=names.map((title,i)=>({title,id:String(i),artist:['Vega Field','Della Ray','Alva Lane','Nori West'][i%4],bpm:122+i%6,key:(8+i%4)+'A'}));
   const links=[[0,1],[0,2],[1,3],[2,3],[3,2],[3,4],[4,5],[5,6],[6,7],[6,8],[8,9],[7,9],[9,10],[10,9],[10,11],[11,12],[12,13],[13,14],[14,15],[16,17],[17,18],[18,19],[19,20],[20,21],[22,23],[24,25],[24,26],[27,28],[28,27]].map(([a,b],i)=>({from:String(a),to:String(b),id:'l'+i,note:'',colorSlot:i%4}));
   localStorage.setItem('cuebranch.map.v1',JSON.stringify({version:1,songs,links,current:'3',layouts:{master:{0:{x:450,y:565}}}}));
 });
 await p.reload();
 await p.fill('#search','After');
 await p.click('#closeSongs');
 assert.equal(await p.locator('aside').isVisible(),false);
 await p.click('#focus');
 assert.equal(await p.inputValue('#search'),'After');
 await p.keyboard.press('Escape');
 assert.equal(await p.locator('aside').isVisible(),false);
 await p.click('#arrange');
 const inspect=()=>p.evaluate(()=>{
   const collisions=[],misses=[];
   for(const [i,e] of board.edges.entries()){
     const path=document.querySelectorAll('.wire .shaft')[i];
     for(let t=0;t<path.getTotalLength();t+=5){
       const pt=path.getPointAtLength(t);
       if(board.nodes.some(n=>n!==e.a&&n!==e.b&&Math.abs(pt.x-n.x)<125&&Math.abs(pt.y-n.y)<n.h)){collisions.push(e.link.id);break}
     }
   }
   for(const n of board.nodes){
     if(board.nodes.some(m=>m!==n&&Math.abs(n.x-m.x)<250&&Math.abs(n.y-m.y)<n.h+m.h))misses.push(n.path);
   }
   return {collisions,misses};
 });
 if(process.env.SHOTS){await p.evaluate(()=>$('feedback').hidden=true);await p.screenshot({path:process.env.SHOTS+'/Arrange.png'})}
 assert.deepEqual(await inspect(),{collisions:[],misses:[]});
 assert.equal(await p.locator('.node').count(),29);
 await p.click('#undoMove');
 assert.equal(await p.evaluate(()=>board.byId.get('0').x),450);
 await p.click('#arrange');
 await p.locator('.note[data-link="l2"]').click();
 await p.check('[name=slot][value="1"]');
 await p.click('summary');
 await p.fill('[name=ink1]','#f34589');
 await p.click('#save');
 await p.reload();
 assert.equal(await p.evaluate(()=>arrowInk(data.links[2])),'#f34589');
 assert.equal(await p.evaluate(()=>arrowInk(data.links[1])),'#f34589');
 assert.equal(await p.evaluate(()=>arrowInk(data.links[4])),'#61d9fd');
 await p.locator('.note[data-link="l2"]').click();
 await p.check('[name=slot][value="-1"]');
 await p.click('#save');
 assert.equal(await p.evaluate(()=>arrowInk(data.links[2])),'#9ba5b3');
 if(!await p.locator('aside').isVisible())await p.click('#focus');
 await p.fill('#search','First Light');
 await p.locator('#list [data-song="2"]').click({button:'right'});
 await p.check('[name=songSlot][value="1"]');
 await p.click('summary');
 await p.fill('[name=songInk1]','#fe914b');
 await p.click('#save');
 assert.equal(await p.inputValue('#search'),'First Light');
 assert.equal(await p.locator('#list .tinted').count(),1);
 await p.fill('#search','');
 await p.click('#edit');
 await p.check('[name=songSlot][value="2"]');
 await p.click('#save');
 for(const [id,slot] of [[0,0],[1,3],[4,2],[5,1],[6,0],[7,3]]){
   await p.locator('.track[data-song="'+id+'"]').click({button:'right'});
   await p.check('[name=songSlot][value="'+slot+'"]');
   await p.click('#save');
 }
 await p.reload();
 assert.equal(await p.locator('.node.tinted').count(),8);
 assert.equal(await p.locator('#list .tinted').count(),8);
 assert.equal(await p.evaluate(()=>arrowInk(data.links[1])),'#f34589');
 assert.equal(await p.evaluate(()=>board.byId.get('2').el.style.getPropertyValue('--songInk')),'#fe914b');
 if(process.env.SHOTS)await p.screenshot({path:process.env.SHOTS+'/SongColors.png'});
 await p.locator('.track[data-song="2"]').click({button:'right'});
 await p.check('[name=songSlot][value="-1"]');
 await p.click('#cancel');
 assert.equal(await p.locator('.node.tinted').count(),8);
 await p.locator('.track[data-song="2"]').click({button:'right'});
 await p.check('[name=songSlot][value="-1"]');
 await p.click('#save');
 assert.equal(await p.locator('.node.tinted').count(),7);
 await p.click('#link');
 await p.fill('[name=title]','New color');
 await p.check('[name=songSlot][value="1"]');
 await p.check('[name=slot][value="0"]');
 await p.click('#save');
 assert.equal(await p.evaluate(()=>data.songs.at(-1).colorSlot),1);
 assert.equal(await p.evaluate(()=>data.links.at(-1).colorSlot),0);
 console.log('Passed song swatches, search, graph, palette isolation, persistence, cancel, clear and linked song creation.');
 // A narrow opening chain followed by several interlinked branches.
 await p.evaluate(()=>{
   const titles=['You Are In My System','Gets Like That','(It Goes Like) Nanana','Sexy Bitch','Still Sleepless','Doses & Mimosas','Heads Will Roll','Bulletproof','Shots','Party Rock Anthem','Where Have You Been','The Days','Candi Staton','I Love It','We Found Love','Last Christmas','Gonna Make You Sweat','No Hands','Lady'];
   const songs=titles.map((title,i)=>({title,id:String(i),artist:'',bpm:130,key:'9A'}));
   const links=[[0,1],[1,2],[2,3],[2,4],[3,4],[4,3],[3,5],[4,5],[5,6],[5,7],[6,8],[9,6],[6,9],[7,10],[8,11],[12,9],[9,13],[10,14],[11,17],[17,14],[14,17],[15,12],[13,16],[16,18]].map(([a,b],i)=>({from:String(a),to:String(b),id:'end'+i,note:''}));
   commit({version:1,songs,links,current:'17'});
 });
 await p.click('#arrange');
 await p.evaluate(()=>$('feedback').hidden=true);
 if(process.env.SHOTS)await p.screenshot({path:process.env.SHOTS+'/Branches.png'});
 for(const [width,height,hide] of [[1640,980,false],[1280,900,false],[1920,820,true],[1440,900,true]]){
   await p.setViewportSize({width,height});
   if(await p.locator('aside').isVisible()===hide)await p.click('#focus');
   await p.click('#arrange');
   assert.deepEqual(await inspect(),{collisions:[],misses:[]});
   const result=await p.evaluate(()=>{
     const {nodes,edges}=board;
     const terminal=nodes.slice(11);
     return {
       columns:new Set(terminal.map(n=>n.x)).size,
       stacked:edges.filter(({a,b})=>a.x===b.x&&Math.abs(a.y-b.y)>rowHeight+50).length,
       detours:[...document.querySelectorAll('.shaft')].filter(path=>path.getAttribute('d').includes('Q')).length,
       fitted:$('map').scrollWidth<=$('map').clientWidth+1&&$('map').scrollHeight<=$('map').clientHeight+1
     };
   });
   assert.ok(result.columns>=3,JSON.stringify(result));
   assert.equal(result.stacked,0);
   assert.equal(result.detours,0);
   assert.ok(result.fitted);
 }
 console.log('Passed branching routes at four window sizes.');
 assert.deepEqual(errors,[]);
 console.log('Passed sidebar, layout, obstacle routing, undo, palette persistence and reset.');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
