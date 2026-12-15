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
 assert.deepEqual(errors,[]);
 console.log('Passed sidebar, layout, obstacle routing, undo, palette persistence and reset.');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
