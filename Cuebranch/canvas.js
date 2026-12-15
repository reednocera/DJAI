// One position per song across the entire library. Preserve legacy layouts on disk.
const cardWidth=250, rowHeight=198, column=344;
let board=null,drag=null,ignoreClick=false,lastMove=null,queuedMove=null;
const layoutKey=()=> 'master';
const limits=(x,min,max)=>Math.max(min,Math.min(max,x));
const nameOf=t=>[t.title,t.artist].filter(Boolean).join(' · ');
function disc(track){
  const hue=[...track.title].reduce((h,c)=>(h*31+c.charCodeAt(0))%360,127);
  return `<i class="disc" style="--hue:${hue}" aria-hidden="true"></i>`;
}
function graphNotice(text){
  $('feedback').textContent=text;
  $('feedback').hidden=false;
  clearTimeout(graphNotice.timeout);
  graphNotice.timeout=setTimeout(()=>$('feedback').hidden=true,3400);
}
function graphSaved(ok){
  if(ok)lastMove=queuedMove;
  else if(queuedMove){render();graphNotice('Could not save the graph. Check available storage.');}
  queuedMove=null;
}
function saveGraph(next,message){
  if(pending||!ready)return;
  queuedMove={previous:data,message,key:layoutKey(next.current),added:next.links.length>data.links.length?next.links.at(-1).id:null};
  commit(next);
}
function point(x,y){
  return {x:Math.round(limits(x,cardWidth/2+20,100000)),y:Math.round(limits(y,99,100000))};
}
function place(next,root,path,pos){
  const key=layoutKey(root);
  return {...next,layouts:{...next.layouts,[key]:{...next.layouts?.[key],[path]:point(pos.x,pos.y)}}};
}
// Keep a card reachable even when a drop lands alongside an existing branch.
function vacant(pos,exclude){
  const others=(board?.nodes||[]).filter(n=>n!==exclude);
  const free=p=>!others.some(n=>Math.abs(n.x-p.x)<cardWidth+26&&Math.abs(n.y-p.y)<190);
  if(free(pos))return pos;
  const options=[];
  for(const n of others){
    for(const dx of [-285,0,285])for(const dy of [-rowHeight,0,rowHeight]){
      if(dx||dy)options.push(point(n.x+dx,n.y+dy));
    }
  }
  const distance=p=>Math.hypot(p.x-pos.x,p.y-pos.y);
  return options.sort((a,b)=>distance(a)-distance(b)).find(free)||pos;
}
function connector({a,b,link,reverse}){
  const color=link.from===data.current?'#c1f85a':link.to===data.current?'#bdaaff':'#78848f';
  const vertical=Math.abs(a.x-b.x)<cardWidth+12;
  const sign=(vertical?b.y-a.y:b.x-a.x)>0?1:-1;
  const offset=reverse?sign*25:0;
  const pair=(u,v)=>vertical?v+' '+u:u+' '+v;
  const start=vertical?a.y+sign*a.el.offsetHeight/2:a.x+sign*125;
  const end=vertical?b.y-sign*b.el.offsetHeight/2:b.x-sign*125;
  const left=(vertical?a.x:a.y)+offset,right=(vertical?b.x:b.y)+offset;
  const mid=(start+end)/2;
  // Route long links through the gutter so intervening cards stay clear.
  let d;
  if(Math.abs(end-start)>(vertical?rowHeight:column)){
    const lane=left-sign*(vertical?150:99);
    d=`M${pair(start,left)} L${pair(start+sign*18,left)} L${pair(start+sign*18,lane)} L${pair(end-sign*18,lane)} L${pair(end-sign*18,right)} L${pair(end,right)}`;
  }else{
    d=`M${pair(start,left)} C${pair(mid,left)} ${pair(mid,right)} ${pair(end,right)}`;
  }
  const tip=end-sign*13;
  return `<g class="wire" data-link="${esc(link.id)}" style="color:${color}"><title>${esc(a.song.title+' → '+b.song.title+' · '+(link.note||'Edit transition'))}</title>
    <path d="${d}" stroke="transparent" stroke-width="16" fill="none"/>
    <path d="${d}" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" fill="none"/>
    <path d="M${pair(tip,right)} L${pair(tip-sign*10,right-6)} L${pair(tip-sign*10,right+6)} Z" fill="currentColor"/></g>`;
}
function wires(){
  $('lines').innerHTML=board.edges.map(connector).join('');
}
$('map').addEventListener('click',e=>{
  const hide=e.target.closest('.hideCard');
  if(hide){
    const id=nodeAt(hide).song.id;
    saveGraph({...data,pinned:data.pinned.filter(x=>x!==id)},'Removed from graph');
    return;
  }
  const wire=e.target.closest('.wire');
  if(wire)linkForm(data.links.find(l=>l.id===wire.dataset.link));
});
function nodeHTML(n){
  const s=n.song,l=n.edge,f=l?fit(song(l.from),song(l.to)):null;
  const meta=[s.bpm?s.bpm+' BPM':'',s.key].filter(Boolean);
  const source=s.id===data.current;
  const note=edge=>`<button class="note ${edge.to===data.current?'before':'after'}" data-link="${esc(edge.id)}" title="${esc(edge.note||'Edit transition')}">${esc(edge.note||'Edit transition')}</button>`;
  return `<div class="node ${source?'root':''}" data-index="${n.index}"  style="left:${n.x}px;top:${n.y}px">
    <button class="track" data-song="${esc(s.id)}" title="${esc(nameOf(s))} · Drag to move">
      <div class="identity">${disc(s)}<span><strong>${esc(s.title)}</strong><small>${esc(s.artist||'')}</small></span></div>
      <div class="meta">${esc(meta.join('  ·  '))||'—'}${source?'<b>Current</b>':''}</div>
      ${f?`<div class="fit"><span class="${f.tone}">${f.harmony}</span><span class="${f.tempo}">${f.pace}</span></div>`:''}
    </button>
    ${l?n.related.map(note).join(''):source?'<button class="note" id="branch">Add transition</button>':`<div class="degree">${n.inputs} in · ${n.outputs} out</div>`}
    ${!n.neighbors.size?'<button class="hideCard" title="Remove from graph and keep in library" aria-label="Remove from graph">×</button>':''}
    <button class="socket" aria-label="Connect ${esc(s.title)}" title="Drag to another song to connect, or click to choose a song">+</button>
  </div>`;
}
function moveCard(n){
  n.el.style.left=n.x+'px';n.el.style.top=n.y+'px';

}
function scaleBoard(zoom,fitAll=false){
  const map=$('map'),chart=$('chart');
  const {nodes}=board;
  const width=Math.max(0,...nodes.map(n=>n.x))+cardWidth/2+36;
  const height=Math.max(0,...nodes.map(n=>n.y))+110;
  const ratio=Math.min(map.clientWidth/width,(map.clientHeight-8)/height);
  board.zoom=limits(fitAll?Math.min(1.15,ratio):zoom,Math.min(.28,ratio),1.8);
  const z=board.zoom;
  chart.style.width=Math.max(width,map.clientWidth/z)+'px';
  chart.style.height=Math.max(height,map.clientHeight/z)+'px';
  chart.style.transform='scale('+z+')';
  $('tree').style.width=Math.ceil(Math.max(map.clientWidth,width*z))+'px';
  $('tree').style.height=Math.ceil(Math.max(map.clientHeight,height*z))+'px';
  $('zoom').textContent=Math.round(z*100)+'%';
  if(fitAll){map.scrollTop=0;map.scrollLeft=0}
}
function zoomAt(factor,cx,cy){
  const map=$('map'),old=board.zoom;
  const x=(map.scrollLeft+cx)/old,y=(map.scrollTop+cy)/old;
  scaleBoard(old*factor);
  map.scrollLeft=x*board.zoom-cx;map.scrollTop=y*board.zoom-cy;
}

function arrangeSongs(nodes){
  const seen=new Set(),loose=[];
  let top=110,base=0,bottom=110;
  const columns=Math.max(3,Math.ceil(Math.sqrt(nodes.length*.85)));
  // Traverse both directions from a source in each connected component.
  // A shared destination or a loop never creates another copy of a song.
  const starts=[...nodes].sort((a,b)=>(!b.inputs)-(!a.inputs)||b.outputs-a.outputs);
  for(const start of starts){
    if(seen.has(start))continue;
    if(!start.neighbors.size){loose.push(start);continue}
    const levels=[[start]];
    seen.add(start);
    for(const layer of levels){
      const next=[];
      for(const n of layer)for(const other of n.neighbors){
        if(!seen.has(other)){seen.add(other);next.push(other)}
      }
      if(next.length)levels.push(next);
    }
    const wrap=columns;
    if(base+levels.length>columns){top=bottom;base=0}
    let y=top;
    for(let i=0;i<levels.length;i+=wrap){
      const band=levels.slice(i,i+wrap);
      const rows=Math.max(...band.map(layer=>layer.length));
      band.forEach((layer,j)=>layer.forEach((n,k)=>{
        n.x=165+column*(base+(i/wrap%2?wrap-1-j:j));
        n.y=y+rowHeight*(k+(rows-layer.length)/2);
      }));
      y+=rows*rowHeight+40;
    }
    bottom=Math.max(bottom,y);
    base+=Math.min(wrap,levels.length);
  }
  top=bottom;
  const cols=columns;
  loose.forEach((n,i)=>{n.x=165+i%cols*column;n.y=top+Math.floor(i/cols)*rowHeight});
}
function locateSong(id){
  const n=board.byId.get(id),map=$('map');
  if(!n)return;
  if(board.zoom<.55)scaleBoard(.85);
  map.scrollLeft=n.x*board.zoom-map.clientWidth/2;
  map.scrollTop=n.y*board.zoom-map.clientHeight/2;
}
function drawBoard(){
  const map=$('map'),key=layoutKey(),layout=data.layouts?.[key]||{};
  const previous=board;
  const oldX=map.scrollLeft,oldY=map.scrollTop;
  // Layout entries may include unrelated songs from older versions.
  const visible=new Set(data.pinned||[]);
  for(const {from,to} of data.links){visible.add(from);visible.add(to)}
  const nodes=data.songs.filter(s=>visible.has(s.id)).map((song,index)=>({song,index,path:song.id,neighbors:new Set(),related:[],inputs:0,outputs:0}));
  const byId=new Map(nodes.map(n=>[n.song.id,n])),root=byId.get(data.current);
  const edges=data.links.map(link=>{
    const a=byId.get(link.from),b=byId.get(link.to);
    a.neighbors.add(b);b.neighbors.add(a);a.outputs++;b.inputs++;
    if(a===root){b.edge=link;b.related.push(link)}
    if(b===root){a.edge??=link;a.related.push(link)}
    return {a,b,link};
  });
  const directions=new Set(edges.map(({a,b})=>a.index+':'+b.index));
  for(const e of edges)e.reverse=directions.has(e.b.index+':'+e.a.index);
  arrangeSongs(nodes);
  const placed=[];
  for(const n of nodes){
    const saved=layout[n.path];
    if(Number.isFinite(saved?.x)&&Number.isFinite(saved?.y)){
      Object.assign(n,point(saved.x,saved.y));placed.push(n);n.fixed=true;
    }
  }
  for(const n of nodes.filter(n=>!n.fixed)){
    while(placed.some(p=>Math.abs(p.x-n.x)<cardWidth+22&&Math.abs(p.y-n.y)<190))n.y+=rowHeight;
    placed.push(n);
  }
  const z=previous?.zoom||1;
  board={key,nodes,root,edges,byId,zoom:z};
  map.innerHTML=`<div id="tree"><div id="chart"><svg id="lines" aria-hidden="true"></svg>${nodes.map(nodeHTML).join('')}
    </div></div>${nodes.length?'':'<div class="emptyMap"><strong>Drag a song here</strong><span>Drop on a song to connect it, or on open space to place it.</span></div>'}`;
  for(const n of nodes)n.el=$('chart').querySelector('[data-index="'+n.index+'"]');
  if($('branch'))$('branch').onclick=()=>linkForm();
  $('undoMove').disabled=!lastMove||lastMove.key!==key;
  $('undoMove').textContent=['Song connected','Song imported'].includes(lastMove?.message)?'Undo import':lastMove?.message==='Removed from graph'?'Undo removal':'Undo drag';
  $('arrange').disabled=!Object.keys(layout).length;
  scaleBoard(z,nodes.length>0&&nodes.length<=14&&!Object.keys(layout).length&&(!previous||nodes.length!==previous.nodes.length));wires();
  if(previous&&previous.nodes.length===nodes.length){
    map.scrollLeft=oldX;map.scrollTop=oldY;
  }else if(nodes.length>14)locateSong(data.current);
  if(lastMove?.added){
    const added=edges.find(e=>e.link.id===lastMove.added);
    if(added&&nodes.length<=14&&!Object.keys(layout).length)scaleBoard(1,true);
    else if(added)locateSong((incoming?added.a:added.b).song.id);
    delete lastMove.added;
  }
}
function nodeAt(el){
  const card=el?.closest('.node');
  return card?board.nodes[Number(card.dataset.index)]:null;
}
function canvasPoint(e){
  const box=($('chart')||$('map')).getBoundingClientRect(),z=board?.zoom||1;
  return point((e.clientX-box.left)/z,(e.clientY-box.top)/z);
}
function pairFor(anchor,id){
  return incoming?{from:id,to:anchor}:{from:anchor,to:id};
}
function pinSong(base,id,pos){
  const pinned=[...new Set([...(base.pinned||[]),id])];
  const layout={...base.layouts?.master};
  for(const n of board?.nodes||[])layout[n.path]=point(n.x,n.y);
  const next={...base,pinned,layouts:{...base.layouts,master:layout}};
  return place(next,data.current,id,vacant(pos,board?.byId.get(id)));
}
function addBranch(n,id){
  const anchor=n.song.id;
  if(anchor===id)return graphNotice('Choose a different song.');
  const pair=pairFor(anchor,id);
  if(data.links.some(l=>l.from===pair.from&&l.to===pair.to))return graphNotice('That transition is already saved.');
  const edge={id:newId(),...pair,note:''};
  saveGraph(withBranch(data,n,edge),'Transition saved');
}
function withBranch(base,n,edge){
  const id=edge.from===n.song.id?edge.to:edge.from;
  const other=board.byId.get(id);
  let next={...base,links:[...base.links,edge]};
  if(!other&&base.layouts?.master){
    next=place(next,data.current,id,vacant(point(n.x+column,n.y)));
  }
  return next;
}
function clearMarks(){
  document.querySelectorAll('.receiving').forEach(el=>el.classList.remove('receiving'));
  $('map').classList.remove('dropping');
  $('dragLabel').hidden=true;
  $('guide').replaceChildren();
}
function mark(n,e,text){
  document.querySelectorAll('.receiving').forEach(el=>el.classList.remove('receiving'));
  n?.el.classList.add('receiving');
  $('dragLabel').hidden=false;
  $('dragLabel').textContent=text;
  $('dragLabel').style.left=Math.max(8,Math.min(e.clientX+16,innerWidth-$('dragLabel').offsetWidth-12))+'px';
  $('dragLabel').style.top=Math.max(8,Math.min(e.clientY+17,innerHeight-60))+'px';
}
function endDrag(cancel=false){
  if(!drag)return;
  const d=drag;drag=null;
  clearMarks();document.body.classList.remove('dragging');
  d.node?.el.classList.remove('moving');
  if(!d.active)return;
  if(cancel&&d.el.hasPointerCapture(d.pointer))d.el.releasePointerCapture(d.pointer);
  ignoreClick=true;setTimeout(()=>ignoreClick=false,0);
  if(cancel){
    if(d.kind==='move'){Object.assign(d.node,d.origin);moveCard(d.node);wires()}
    return;
  }
  if(d.kind==='move'){
    const pos=vacant(point(d.node.x,d.node.y),d.node);
    saveGraph(place(data,data.current,d.node.path,pos),'Position saved');
  }else if(d.kind==='library'&&d.over){
    if(d.overNode)addBranch(d.overNode,d.id);
    else saveGraph(pinSong(data,d.id,d.point),'Song placed');
  }else if(d.kind==='wire'&&d.overNode){
    addBranch(d.node,d.overNode.song.id);
  }
}
document.addEventListener('pointerdown',e=>{
  if(!ready||!board||pending||e.button!==0||!e.isPrimary||$('modal').open)return;
  const lib=e.target.closest('#list [data-song]'),node=nodeAt(e.target);
  const kind=lib?'library':e.target.closest('.socket')?'wire':e.target.closest('.track')?'move':
    e.target.closest('#map')&&!e.target.closest('button,.node,.wire')?'pan':null;
  if(!kind)return;
  drag={kind,id:lib?.dataset.song,node,pointer:e.pointerId,x:e.clientX,y:e.clientY,el:e.target.closest('button')||$('map'),
    origin:node?{x:node.x,y:node.y}:null,left:$('map').scrollLeft,top:$('map').scrollTop};
});
document.addEventListener('pointermove',e=>{
  const d=drag;
  if(!d||e.pointerId!==d.pointer)return;
  const dx=e.clientX-d.x,dy=e.clientY-d.y;
  if(!d.active&&Math.hypot(dx,dy)<5)return;
  if(!d.active){
    d.active=true;d.el.setPointerCapture(e.pointerId);
    document.body.classList.add('dragging');
  }
  if(d.kind==='pan'){
    $('map').scrollLeft=d.left-dx;$('map').scrollTop=d.top-dy;return;
  }
  if(d.kind==='move'){
    Object.assign(d.node,point(d.origin.x+dx/board.zoom,d.origin.y+dy/board.zoom));
    d.node.el.classList.add('moving');moveCard(d.node);wires();return;
  }
  const el=document.elementFromPoint(e.clientX,e.clientY);
  d.over=!!el?.closest('#map');d.overNode=nodeAt(el);
  d.point=canvasPoint(e);
  const anchor=d.kind==='wire'?d.node:d.overNode;
  if(!anchor){
    $('guide').replaceChildren();
    mark(null,e,d.over?'Place '+song(d.id).title+' without a transition':'Drop on the map');
    return;
  }
  const other=d.kind==='wire'?d.overNode?.song:song(d.id);
  const box=anchor.el.getBoundingClientRect(),x=box.right,y=(box.top+box.bottom)/2;
  $('guide').innerHTML=`<path d="M${x} ${y} Q${x+65} ${y} ${e.clientX} ${e.clientY}" fill="none" stroke="#bafa62" stroke-width="2" stroke-dasharray="6 5"/>`;
  const titles=other?[anchor.song.title,other.title]:[];
  const match=other&&(incoming?fit(other,anchor.song):fit(anchor.song,other));
  if(incoming)titles.reverse();
  mark(d.overNode,e,!d.over?'Drop on the map':!other?'Drop on another song':other===anchor.song?'Choose another song':titles.join(' → ')+'   ·   '+match.harmony+'   ·   '+match.pace);
});
document.addEventListener('pointerup',e=>{if(drag?.pointer===e.pointerId)endDrag()});
document.addEventListener('pointercancel',()=>endDrag(true));
window.addEventListener('blur',()=>endDrag(true));
document.addEventListener('keydown',e=>{if(e.key==='Escape')endDrag(true)});
document.addEventListener('click',e=>{
  if(ignoreClick){e.preventDefault();e.stopImmediatePropagation();return}
  if(e.target.closest('.socket')){
    const n=nodeAt(e.target);
    if(n.song.id!==data.current)follow(n.song.id);
    linkForm();
  }
},true);
$('undoMove').onclick=()=>{if(!pending&&lastMove)commit(lastMove.previous)};
$('arrange').onclick=()=>{
  const layouts={...data.layouts};delete layouts[board.key];
  board=null;saveGraph({...data,layouts},'Layout reset');
};
$('zoomIn').onclick=()=>zoomAt(1.15,$('map').clientWidth/2,$('map').clientHeight/2);
$('zoomOut').onclick=()=>zoomAt(1/1.15,$('map').clientWidth/2,$('map').clientHeight/2);
$('zoom').onclick=()=>scaleBoard(1,true);
$('map').addEventListener('wheel',e=>{
  if(!board||!e.ctrlKey)return;
  e.preventDefault();
  const box=$('map').getBoundingClientRect();
  zoomAt(Math.exp(-e.deltaY*.01),e.clientX-box.left,e.clientY-box.top);
},{passive:false});
