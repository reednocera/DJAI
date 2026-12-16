const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path');
const url='http://127.0.0.1:48602/';
function wav(bpm,minor,root,seconds=12){
  const rate=22050,len=rate*seconds;
  const out=Buffer.alloc(44+len*2);
  out.write('RIFF');out.writeUInt32LE(36+len*2,4);out.write('WAVEfmt ',8);out.writeUInt32LE(16,16);
  out.writeUInt16LE(1,20);out.writeUInt16LE(1,22);out.writeUInt32LE(rate,24);out.writeUInt32LE(rate*2,28);
  out.writeUInt16LE(2,32);out.writeUInt16LE(16,34);out.write('data',36);out.writeUInt32LE(len*2,40);
  const chord=[root,root+(minor?3:4),root+7].map(k=>261.625565*2**(k/12));
  for(let i=0;i<len&&bpm;i++){
    const t=i/rate,p=t%(60/bpm);
    const v=.60*Math.exp(-45*p)*Math.sin(2*Math.PI*68*p)+(.055+.115*Math.exp(-p*5))*chord.reduce((v,f)=>v+Math.sin(2*Math.PI*f*t),0);
    out.writeInt16LE(Math.round(v*26000),44+i*2);
  }
  return {name:'Artist - Beat '+bpm+'.wav',mimeType:'audio/wav',buffer:out};
}
const xml=(bpm='124.50')=>({name:'rekordbox.xml',mimeType:'text/xml',buffer:Buffer.from(`<?xml version="1.0"?>
<DJ_PLAYLISTS Version="1.0.0"><COLLECTION Entries="300">
<TRACK TrackID="42" Name="Intro &amp; Break" Artist="Mira" AverageBpm="${bpm}" Tonality="Am" Location="file://localhost/Music/Intro.mp3" Comments="Outro is clean"><TEMPO Bpm="124.50"/><TEMPO Bpm="126"/></TRACK>
<TRACK TrackID="43" Name="City Light" Artist="Ivo" Tonality="9A" Location="file://localhost/Music/City%20Light.mp3"><TEMPO Bpm="125"/></TRACK>
${Array.from({length:298},(_,i)=>'<TRACK TrackID="'+(100+i)+'" Name="Track '+i+'" Tonality="C" />').join('')}
</COLLECTION><PLAYLISTS><NODE><TRACK Key="42"/></NODE></PLAYLISTS></DJ_PLAYLISTS>`)});
(async()=>{
const b=await chromium.launch({executablePath:process.env.CHROME||'/usr/bin/chromium'});
try{
 const p=await b.newPage({viewport:{width:1440,height:840}}),errors=[],requests=[];
 p.on('pageerror',e=>{errors.push(e.message);console.log(e.message)});
 p.on('request',r=>{if(r.url()!==url)requests.push(r.url())});
 p.setDefaultTimeout(10000);
 await p.route(url,r=>r.fulfill({contentType:'text/html',path:path.join(__dirname,'index.html')}));
 await p.goto(url);
 const upload=async files=>{await p.setInputFiles('#files',files);await p.waitForSelector('#fields .records',{state:'attached',timeout:45000})};
 const songs=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('cuebranch.map.v1')).songs);
 await upload(xml());await p.click('#save');
 assert.equal((await songs()).length,300);
 assert.equal(await p.locator('.node').count(),0);
 await p.click('#zoom');
 assert.ok(await p.evaluate(()=>Number.isFinite(board.zoom)));
 await p.locator('#list button').last().click();
 assert.equal(await p.locator('.node').count(),0);
 await p.locator('#list [data-song="'+(await songs())[0].id+'"]').click();
 assert.equal((await songs())[1].bpm,'125');
 await p.getByText('Outro is clean',{exact:true}).waitFor();
 await p.click('#edit');
 assert.equal(await p.inputValue('[name=bpm]'),'124.5');
 await p.check('[name=songSlot][value="2"]');
 await p.fill('[name=bpm]','126');await p.fill('[name=notes]','Last drop at 2:32');await p.click('#save');
 assert.equal(await p.locator('.node').count(),0);
 assert.equal(await p.locator('#list .tinted').count(),1);
 await p.click('#link');await p.selectOption('#other',{index:1});
 await p.locator('#newSong .close',{hasText:'Neighboring keys'}).waitFor();
 await p.fill('[name=note]','Swap after 16');await p.click('#save');
 await p.reload();
 await p.locator('.fit').waitFor();
 assert.equal(await p.locator('.node').count(),2);
 await upload(xml('129'));
 assert.equal(await p.isDisabled('#save'),true);
 await p.click('#cancel');
 const s=(await songs())[0];
 assert.equal(s.colorSlot,2);assert.equal(s.bpm,'126');assert.equal(s.bpmSource,'Manual');assert.equal(s.notes,'Last drop at 2:32');
 assert.equal(await p.locator('.node.root .note').innerText(),'Add transition');
 assert.equal(await p.locator('.node:not(.root) .note').innerText(),'Swap after 16');
 await p.click('#compare');await p.fill('#find','ivo');
 await p.locator('#result').getByText(/\+0.80%/).waitFor();
 if(process.env.SHOTS)await p.screenshot({path:process.env.SHOTS+'/Compare.png'});
 await p.click('#save');
 const keys=await p.evaluate(()=>['A minor','C major','F♯m','Gb','D♭ minor','12A','01B','G#','C#m','unknown'].map(camelot));
 assert.deepEqual(keys,['8A','8B','11A','2B','12A','12A','1B','4B','12A','']);
 assert.equal(await p.evaluate(()=>fit({key:'12B',bpm:70},{key:'1B',bpm:140}).pace),'½× · Same tempo');
 assert.equal(await p.evaluate(()=>fit({key:'Am'},{key:'C'}).harmony),'Relative keys');
 await upload({name:'bad.xml',mimeType:'text/xml',buffer:Buffer.from('<invalid>')});
 assert.ok(await p.isDisabled('#save'));await p.click('#cancel');
 console.log('300-track Rekordbox XML import, duplicate prevention, comments, manual overrides, notes, graph, comparison, key math and malformed XML passed.');
 const tempos=[76,90,97.5,110,120,124,128.5,135,145,160,174];
 const files=tempos.map((bpm,i)=>wav(bpm,!!(i%2),i,i===4?65:12));
 await upload([...files,wav(0,false,0),{name:'broken.wav',mimeType:'audio/wav',buffer:Buffer.from('oops')}]);
 await p.locator('.issues',{hasText:'broken.wav'}).waitFor();
 await p.click('#save');
 const imported=(await songs()).slice(300);
 assert.equal(imported.length,12);
 const expected=['8B','12A','10B','2A','12B','4A','2B','6A','4B','8A','6B'];
 for(const [i,bpm] of tempos.entries()){
   const item=imported[i];
   console.log('BPM',bpm,item.bpm,'key',expected[i],item.key);
   assert.ok(Math.abs(+item.bpm-bpm)<.15);
   assert.equal(item.key,expected[i]);
 }
 assert.equal(imported.at(-1).bpm,'');assert.equal(imported.at(-1).key,'');
 await upload(files[0]);assert.ok(await p.isDisabled('#save'));await p.click('#cancel');
 await p.setInputFiles('#files',files.slice(0,2));await p.click('#cancel');
 assert.equal((await songs()).length,312);
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
 console.log('Audio batch, silence, corrupt input, duplicate and cancellation tests passed.');
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
