// The library is shared. Each root and direction has its own arrangement,
// keyed by edge path so two occurrences of the same song can move separately.
const cardWidth=250, rowHeight=176, column=344;
let board=null,drag=null,ignoreClick=false,lastMove=null,queuedMove=null;
const layoutKey=(root=data.current)=> (incoming?'in:':'out:')+root;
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
  const others=board.nodes.filter(n=>n!==exclude);
  const free=p=>!others.some(n=>Math.abs(n.x-p.x)<cardWidth+26&&Math.abs(n.y-p.y)<166);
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
function connector(a,b,depth){
  if(Math.abs(a.x-b.x)<cardWidth+12){
    const down=a.y<b.y?1:-1;
    const ay=a.y+down*a.el.offsetHeight/2,by=b.y-down*b.el.offsetHeight/2,m=(ay+by)/2;
    const x=incoming?a.x:b.x,y=incoming?ay:by,dy=(incoming?down:-down)*9;
    const color=depth===1?'#bafa62':'#b5a1ff';
    return `<path d="M${a.x} ${ay} C${a.x} ${m} ${b.x} ${m} ${b.x} ${by}" fill="none" stroke="${color}" stroke-width="2.1"/><path d="M${x} ${y}l-5 ${dy}h10z" fill="${color}"/>`;
  }
  const sign=a.x<=b.x?1:-1;
  const start=a.x+sign*cardWidth/2,end=b.x-sign*cardWidth/2;
  const bend=Math.max(35,Math.abs(end-start)*.47);
  const color=depth===1?'#bafa62':'#b5a1ff';
  const d=`M${start} ${a.y} C${start+sign*bend} ${a.y} ${end-sign*bend} ${b.y} ${end} ${b.y}`;
  const x=incoming?start:end,y=incoming?a.y:b.y,tip=(incoming?sign:-sign)*10;
  return `<path d="${d}" stroke="${color}" stroke-width="2.1" fill="none"/><path d="M${x} ${y}l${tip} -5v10z" fill="${color}"/>`;
}
function wires(){
  $('lines').innerHTML=board.nodes.filter(n=>n.parent).map(n=>connector(n.parent,n,n.depth)).join('');
}
function nodeHTML(n){
  const s=n.song,l=n.edge,f=l?fit(song(l.from),song(l.to)):null;
  const meta=[s.bpm?s.bpm+' BPM':'',s.key].filter(Boolean);
  const source=n.depth===0;
  return `<div class="node ${source?'root':''}" data-index="${n.index}" data-depth="${n.depth}" style="left:${n.x}px;top:${n.y}px">
    <button class="track" data-song="${esc(s.id)}" title="${esc(nameOf(s))} · Drag to move">
      <div class="identity">${disc(s)}<span><strong>${esc(s.title)}</strong><small>${esc(s.artist||'')}</small></span></div>
      <div class="meta">${esc(meta.join('  ·  '))||'—'}${source?'<b>Current</b>':''}</div>
      ${f?`<div class="fit"><span class="${f.tone}">${f.harmony}</span><span class="${f.tempo}">${f.pace}</span></div>`:''}
    </button>
    ${l?`<button class="note" data-link="${esc(l.id)}" title="${esc(l.note||'Edit transition')}">${esc(l.note||'Edit transition')}</button>`:'<button class="note" id="branch">Add transition</button>'}
    <button class="socket" aria-label="Connect ${esc(s.title)}" title="Drag to another song to connect, or click to choose a song">+</button>
  </div>`;
}
function moveCard(n){
  n.el.style.left=n.x+'px';n.el.style.top=n.y+'px';
  if($('landing')){$('landing').style.left=n.x+column+'px';$('landing').style.top=n.y+'px'}
}
function scaleBoard(zoom,fitAll=false){
  const map=$('map'),chart=$('chart');
  const {nodes}=board;
  const width=Math.max(...nodes.map(n=>n.x))+(nodes.length===1?column:0)+cardWidth/2+36;
  const height=Math.max(...nodes.map(n=>n.y))+110;
  const ratio=Math.min(map.clientWidth/width,(map.clientHeight-8)/height);
  board.zoom=limits(fitAll?Math.min(1.15,ratio):zoom,.28,1.8);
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
function drawBoard(){
  const map=$('map'),key=layoutKey(),layout=data.layouts?.[key]||{};
  const previous=board?.key===key?board:null;
  const oldX=map.scrollLeft,oldY=map.scrollTop;
  const edges=new Map(),nodes=[];
  for(const l of data.links){
    const id=incoming?l.to:l.from;
    if(!edges.has(id))edges.set(id,[]);
    edges.get(id).push(l);
  }
  const target=l=>incoming?l.from:l.to;
  const levels=(edges.get(data.current)||[]).reduce((n,l)=>n+(edges.get(target(l))?.length||1),0)>60?1:2;
  let slot=0;
  function visit(id,depth,parent,edge,path){
    const n={index:nodes.length,song:song(id),depth,parent,edge,path};
    nodes.push(n);
    const children=depth<levels?(edges.get(id)||[]).map(l=>visit(target(l),depth+1,n,l,path+'/'+l.id)):[];
    n.y=children.length?(children[0].y+children.at(-1).y)/2:(slot++)*rowHeight+110;
    return n;
  }
  const root=visit(data.current,0,null,null,'root');
  const step=limits((map.clientWidth-315)/2,315,410);
  const z=previous?.zoom||Math.min(1,map.clientWidth/(nodes.length===1?650:315+step*levels));
  const shift=Math.max(0,(map.clientHeight/z-((slot-1)*rowHeight+220))/2);
  const placed=[];
  for(const n of nodes){
    const saved=layout[n.path];
    n.fixed=Number.isFinite(saved?.x)&&Number.isFinite(saved?.y);
    Object.assign(n,n.fixed?point(saved.x,saved.y):point(165+step*n.depth,n.y+shift));
    if(n.fixed)placed.push(n);
  }
  for(const n of nodes.filter(n=>!n.fixed)){
    while(placed.some(p=>Math.abs(p.x-n.x)<cardWidth+22&&Math.abs(p.y-n.y)<164))n.y+=rowHeight;
    placed.push(n);
  }
  board={key,nodes,root,levels,zoom:z};
  map.innerHTML=`<div id="tree"><div id="chart"><svg id="lines" aria-hidden="true"></svg>${nodes.map(nodeHTML).join('')}
    ${nodes.length===1?`<button id="landing" style="top:${root.y}px;left:${root.x+column}px"><span>＋</span> Drop a song here<small>${incoming?'Mix from':'Mix into'} · or click to choose</small></button>`:''}
    </div></div>`;
  for(const n of nodes)n.el=$('chart').querySelector('[data-index="'+n.index+'"]');
  $('branch').onclick=()=>linkForm();
  if($('landing'))$('landing').onclick=()=>linkForm();
  $('undoMove').disabled=!lastMove||lastMove.key!==key;
  $('undoMove').textContent=lastMove?.message==='Song connected'?'Undo import':'Undo drag';
  $('arrange').disabled=!Object.keys(layout).length;
  scaleBoard(z);wires();
  map.scrollLeft=previous?oldX:0;
  map.scrollTop=previous?oldY:Math.max(0,root.y*board.zoom-map.clientHeight/2);
  if(lastMove?.added && lastMove.key===key){
    const added=nodes.find(n=>n.edge?.id===lastMove.added);
    if(added){
      const area=map.getBoundingClientRect(),box=added.el.getBoundingClientRect();
      if(box.right>area.right+1||box.bottom>area.bottom+1||box.left<area.left-1||box.top<area.top-1){
        if(nodes.length<14)scaleBoard(1,true);
        else added.el.scrollIntoView({block:'nearest',inline:'nearest'});
      }
    }
    delete lastMove.added;
  }
}
function nodeAt(el){
  const card=el?.closest('.node');
  return card?board.nodes[Number(card.dataset.index)]:null;
}
function canvasPoint(e){
  const box=$('chart').getBoundingClientRect();
  return point((e.clientX-box.left)/board.zoom,(e.clientY-box.top)/board.zoom);
}
function pairFor(anchor,id){
  return incoming?{from:id,to:anchor}:{from:anchor,to:id};
}
function addBranch(n,id,pos){
  const anchor=n.song.id;
  if(anchor===id)return graphNotice('Choose a different song.');
  const pair=pairFor(anchor,id);
  if(data.links.some(l=>l.from===pair.from&&l.to===pair.to))return graphNotice('That transition is already saved.');
  const edge={id:newId(),...pair,note:''};
  saveGraph(withBranch(data,n,edge,pos),'Transition saved');
}
function withBranch(base,n,edge,pos){
  const anchor=n.song.id;
  let next={...base,links:[...base.links,edge]};
  if(n.depth>=board.levels){
    trail.push(data.current);next.current=anchor;
  }else if(pos){
    const positions={};
    for(const p of board.nodes)positions[p.path]=point(p.x,p.y);
    next.layouts={...next.layouts,[board.key]:positions};
    next=place(next,data.current,n.path+'/'+edge.id,vacant(pos));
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
    addBranch(d.overNode||board.root,d.id,d.overNode?null:d.point);
  }else if(d.kind==='wire'&&d.overNode){
    addBranch(d.node,d.overNode.song.id);
  }
}
document.addEventListener('pointerdown',e=>{
  if(!ready||!board||pending||e.button!==0||!e.isPrimary||$('modal').open)return;
  const lib=e.target.closest('#list [data-song]'),node=nodeAt(e.target);
  const kind=lib?'library':e.target.closest('.socket')?'wire':e.target.closest('.track')?'move':
    e.target.closest('#map')&&!e.target.closest('button,.node')?'pan':null;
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
  const anchor=d.kind==='wire'?d.node:d.overNode||board.root;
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
