const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/chromium'});
 try{
 const p=await b.newPage();
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(4000);
 const url='http://127.0.0.1:48619/';
 await p.route(url,r=>r.fulfill({contentType:'text/html',path:path.join(__dirname,'index.html')}));
 await p.goto(url);
 assert.ok(await p.isDisabled('#printMap'));
 await p.evaluate(()=>{
   const songs=['Afterglow','Daybreak','First Light','Low Tide','Late Checkout','Signal Path','Soft Focus','Not on map'].map((title,i)=>({title,id:String(i),artist:['Vega Field','Della Ray','Alva Lane','Nori West'][i%4],bpm:122+i%6,key:(8+i%4)+'A',colorSlot:i%4}));
   songs[0].notes='Start with the instrumental intro.';
   const links=[[0,1],[0,2],[1,3],[2,3],[3,2],[3,4],[4,5],[5,6]].map(([a,b],i)=>({from:String(a),to:String(b),id:'l'+i,note:['Bring in drums at bar 17.','Cut before the vocal.','Exchange bass on the downbeat.','Loop the final eight bars.'][i%4],colorSlot:i%4}));
   commit({version:1,songs,links,current:'3'});
   scaleBoard(1.8);
   window.print=()=>{};
 });
 await p.click('#printMap');await p.click('#save');
 const count=await p.locator('#paper svg').count();
 assert.ok(count>=2);
 assert.ok(!(await p.locator('#paper').textContent()).includes('Not on map'));
 const pdf=await p.pdf({preferCSSPageSize:true,path:process.env.SAMPLE});
 assert.equal((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)||[]).length,count);
 await p.click('#printMap');await p.selectOption('[name=pages]','map');await p.click('#save');
 assert.equal(await p.locator('#paper svg').count(),1);
 await p.evaluate(()=>{
   data.links[0].note='Very long note & <tag> '.repeat(120)+'last word';
   data.songs[0].notes='a'.repeat(4000);
   data.songs[1].title='A very long name '.repeat(8);
   data.songs[1].artist='X'.repeat(140);
   data.songs[1].notes='This should wrap. '.repeat(210);
 });
 await p.click('#printMap');await p.selectOption('[name=pages]','notes');await p.click('#save');
 assert.ok((await p.locator('#paper').textContent()).includes('last word'));
 await p.emulateMedia({media:'print'});
 const clipped=await p.evaluate(()=>[...document.querySelectorAll('#paper text')].filter(t=>{
   const box=t.getBBox();
   return box.x<15||box.x+box.width>777||box.y+box.height>606;
 }).map(t=>t.textContent.slice(0,20)));
 assert.deepEqual(clipped,[]);
 assert.deepEqual(errors,[]);
 console.log('Passed PDF output, page count, zoom, off-map exclusion, long notes and label bounds.');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
