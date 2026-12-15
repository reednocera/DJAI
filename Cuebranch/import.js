// File reads are limited to the user's selection. A Rekordbox Location is
// an identifier, never a URL to fetch or a path to open.
const normalize=v=>String(v||'').normalize('NFC').trim().toLowerCase();
const tempoText=v=>Number(v)>0&&Number(v)<1000?String(+Number(v).toFixed(4)):'';
function rekordbox(xml){
  if(/<!DOCTYPE|<!ENTITY/i.test(xml))throw Error('Unsupported XML declarations');
  const doc=new DOMParser().parseFromString(xml,'application/xml');
  const collection=doc.querySelector('DJ_PLAYLISTS > COLLECTION');
  if(doc.querySelector('parsererror')||!collection)throw Error('Expected a Rekordbox collection XML export');
  const rows=[];
  for(const t of collection.children){
    if(t.tagName!=='TRACK')continue;
    const attr=k=>(t.getAttribute(k)||'').trim();
    const location=attr('Location'),id=attr('TrackID');
    let file=location.split('/').at(-1);
    try{file=decodeURIComponent(file)}catch{}
    const title=attr('Name')||file.replace(/\.[^.]+$/,'');
    if(!title)continue;
    const tempi=[...t.querySelectorAll('TEMPO')].map(el=>Number(el.getAttribute('Bpm'))).filter(v=>v>0);
    const variable=tempi.some(v=>Math.abs(v-tempi[0])>.5);
    const bpm=tempoText(attr('AverageBpm'))||tempoText(tempi[0]),key=attr('Tonality');
    rows.push({title,artist:attr('Artist'),bpm,key,file,location,rbID:id,comment:attr('Comments'),
      bpmSource:bpm?(variable?'Rekordbox · variable':'Rekordbox'):'',keySource:key?'Rekordbox':''});
  }
  if(!rows.length)throw Error('No named tracks in the collection');
  return rows;
}
function mp3Tags(buffer){
  const b=new Uint8Array(buffer),ascii=(at,n)=>String.fromCharCode(...b.subarray(at,at+n));
  if(ascii(0,3)!=='ID3'||![3,4].includes(b[3])||b[5]&0xc0)return {};
  const size=(at,base)=>b.subarray(at,at+4).reduce((v,x)=>v*base+x,0);
  const end=Math.min(b.length,10+size(6,128)),tags={};
  for(let i=10;i+10<=end;){
    const tag=ascii(i,4),length=size(i+4,b[3]===4?128:256);
    i+=10;
    if(length<1||i+length>end||!tag.charCodeAt(0))break;
    if(['TIT2','TPE1','TBPM','TKEY'].includes(tag)&&length<16384){
      const enc=['windows-1252','utf-16','utf-16be','utf-8'][b[i]];
      if(enc)tags[tag]=new TextDecoder(enc).decode(b.subarray(i+1,i+length)).split('\0')[0].trim();
    }
    i+=length;
  }
  return tags;
}
async function recording(file,stop){
  const buffer=await file.arrayBuffer();
  const digest=await crypto.subtle.digest('SHA-256',buffer);
  const hash=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
  const tags=mp3Tags(buffer);
  const names=file.name.replace(/\.[^.]+$/,'').split(' - ');
  const artist=tags.TPE1||(names.length>1?names.shift():'');
  const title=tags.TIT2||names.join(' - ');
  const ctx=new OfflineAudioContext(1,1,11025);
  const audio=await ctx.decodeAudioData(buffer);
  const mono=audio.getChannelData(0);
  if(audio.numberOfChannels>1){
    const other=audio.getChannelData(1);
    for(let i=0;i<mono.length;i++)mono[i]=(mono[i]+other[i])/2;
  }
  const info=await analyze(mono,audio.sampleRate,stop);
  if(tempoText(tags.TBPM)){info.bpm=tempoText(tags.TBPM);info.bpmSource='File tag'}
  if(camelot(tags.TKEY)){info.key=tags.TKEY;info.keySource='File tag'}
  return {hash,file:file.name,title,artist,...info};
}
function mergeSongs(original,rows){
  const songs=original.map(s=>({...s}));
  const changed=new Set(),added=new Set();
  let skipped=0,record=null;
  for(const row of rows){
    let s=songs.find(t=>row.hash&&t.hash===row.hash||row.location&&t.location===row.location);
    if(!s&&row.rbID&&!row.location)s=songs.find(t=>!t.location&&t.rbID===row.rbID&&normalize(t.title)===normalize(row.title));
    if(!s&&row.file){
      const matches=songs.filter(t=>normalize(t.file)===normalize(row.file)&&
        (row.hash?t.location&&!t.hash:t.hash&&!t.location));
      if(matches.length===1&&normalize(matches[0].title)===normalize(row.title))s=matches[0];
    }
    if(!s){
      s={...row,id:newId(),notes:''};
      record=s;songs.push(s);added.add(s.id);continue;
    }
    record=s;
    const before=JSON.stringify(s);
    for(const field of ['hash','location','rbID','file'])if(row[field])s[field]=row[field];
    if(row.comment)s.comment=row.comment;
    for(const field of ['bpm','key']){
      const source=field+'Source';
      const manual=s[source]==='Manual'||(!s[source]&&s[field]);
      if(row[field]&&!manual&&(!s[field]||row[source]?.startsWith('Rekordbox')||
        (!s[source]?.startsWith('Rekordbox')&&(s[source]!=='File tag'||row[source]==='File tag')))){
        s[field]=row[field];s[source]=row[source];
      }
    }
    if(before===JSON.stringify(s))skipped++;
    else if(!added.has(s.id))changed.add(s.id);
  }
  return {songs,added:added.size,changed:changed.size,skipped,record};
}
let task=null;
async function importFiles(selected,drop=null){
  const files=Array.from(selected);
  if(!ready||pending||!files.length||$('modal').open)return;
  const job={};task=job;
  const stop=()=>task!==job;
  const rows=[],errors=[];
  let result,link,placeOnMap;
  show('Import songs','<p id="progress" role="status"></p><progress id="meter"></progress>',()=>{
    if(!result)return;
    const next={...data,songs:result.songs,current:data.current||result.songs[0]?.id};
    if(placeOnMap)saveGraph(pinSong(next,result.record.id,drop.point),'Song imported');
    else if(link&&$('alsoLink').checked)saveGraph(withBranch(next,drop.node,link),'Song connected');
    else commit(next);
  });
  $('save').disabled=true;
  $('meter').max=files.length;
  for(const [index,file] of files.entries()){
    if(stop())return;
    $('progress').textContent=(index+1)+' / '+files.length+' · '+file.name;
    $('meter').value=index;
    try{
      if(file.size>150*1024*1024)throw Error('File exceeds 150 MB');
      if(/\.xml$/i.test(file.name)){
        const xml=await file.text();
        if(stop())return;
        for(const row of rekordbox(xml))rows.push(row);
      }else rows.push(await recording(file,stop));
    }catch(e){errors.push(file.name+' — '+(e.message||'Unsupported or damaged audio'))}
    await new Promise(resolve=>setTimeout(resolve,0));
  }
  if(stop())return;
  result=mergeSongs(data.songs,rows);
  const ok=result.added+result.changed>0;
  const single=drop&&files.length===1&&result.record&&!/\.xml$/i.test(files[0].name);
  placeOnMap=single&&!drop.node;
  if(single&&drop.node){
    const pair=pairFor(drop.node.song.id,result.record.id);
    if(pair.from!==pair.to&&!data.links.some(l=>l.from===pair.from&&l.to===pair.to)){
      link={id:newId(),...pair,note:''};
    }
  }
  $('save').disabled=!ok&&!link&&!placeOnMap;
  $('save').textContent=placeOnMap?'Place on graph':'Import';
  const missing=rows.filter(r=>!r.bpm||!camelot(r.key)).length;
  $('fields').innerHTML=`<strong>${result.added} new · ${result.changed} updated · ${result.skipped} unchanged</strong>
    ${link?`<label class="row"><input id="alsoLink" type="checkbox" checked style="width:auto">Connect ${esc(result.songs.find(s=>s.id===link.from).title)} → ${esc(result.songs.find(s=>s.id===link.to).title)}</label>`:''}
    <p>${missing?missing+' with missing tempo or unrecognized key. ':''}Manual corrections and your notes stay in place.</p>
    ${errors.length?'<div class="issues">'+errors.map(e=>'<p>'+esc(e)+'</p>').join('')+'</div>':''}
    <div class="records">${rows.map(s=>`<div><span><strong>${esc(s.title)}</strong><small>${esc(s.artist)}</small></span><span>${esc(s.bpm||'—')} BPM<small>${esc(s.bpmSource)}</small></span><span>${esc(s.key||'—')}<small>${esc(s.keySource)}</small></span></div>`).join('')}</div>`;
}
$('import').onclick=()=>$('files').click();
$('files').onchange=e=>{const files=Array.from(e.target.files);e.target.value='';importFiles(files)};
let dropTimer;
document.addEventListener('dragover',e=>{
  e.preventDefault();
  if(!Array.from(e.dataTransfer.types).includes('Files')||$('modal').open)return;
  e.dataTransfer.dropEffect='copy';
  const n=nodeAt(e.target);
  $('map').classList.add('dropping');
  mark(n,e,n?'Import at '+n.song.title:'Drop audio or Rekordbox XML');
  clearTimeout(dropTimer);dropTimer=setTimeout(clearMarks,450);
});
document.addEventListener('drop',e=>{
  e.preventDefault();
  clearMarks();clearTimeout(dropTimer);
  const n=nodeAt(e.target);
  const drop=e.target.closest('#map')?{node:n,point:n?null:canvasPoint(e)}:null;
  importFiles(e.dataTransfer.files,drop);
});
function relation(a,b){
  if(!a||!b)return '';
  const f=fit(a,b);
  return `<div class="relation"><strong>${esc(a.title)} → ${esc(b.title)}</strong>
    <p class="${f.tone}">${f.harmony} · ${f.x||'—'} → ${f.y||'—'}</p>
    <p class="${f.tempo}">${f.pace} · ${esc(a.bpm||'—')} → ${esc(b.bpm||'—')} BPM</p>
    <small>Tempo adjustment on the incoming song to match the outgoing song. ½× and 2× indicate alternate beat counts.</small>
    ${[a,b].map(s=>`<small>${esc(s.title)} · Key ${esc(s.keySource|| (s.key?'Manual':'Key missing'))} · BPM ${esc(s.bpmSource||(s.bpm?'Manual':'BPM missing'))}</small>`).join('')}
    </div>`;
}
$('compare').onclick=()=>{
  const root=song(data.current);
  const options=data.songs.filter(s=>s!==root).sort((a,b)=>a.title.localeCompare(b.title));
  show('Compare songs',`<label>Find a song<input id="find" type="search" placeholder="Title or artist"></label>
    <select id="match" aria-label="Compare with"></select><div id="result"></div>
    <small>Key and tempo only. Green indicates a conventional key match or a tempo change within 3%. Check phrasing and vocals by ear.</small>`,()=>$('modal').close());
  $('save').textContent='Done';$('cancel').hidden=true;
  function draw(){
    const other=song($('match').value);
    $('result').innerHTML=other?(incoming?relation(other,root):relation(root,other)):'No matches';
  }
  $('find').oninput=()=>{
    const matches=options.filter(s=>normalize(s.title+' '+s.artist).includes(normalize($('find').value)));
    $('match').replaceChildren(...matches.map(s=>new Option([s.title,s.artist].filter(Boolean).join(' · '),s.id)));
    draw();
  };
  $('match').onchange=draw;$('find').oninput();
};
