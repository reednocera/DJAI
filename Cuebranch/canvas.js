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
  queuedMove={previous:data,message,fit:message==="Graph arranged",key:layoutKey(next.current),added:next.links.length>data.links.length?next.links.at(-1).id:null};
  commit(next);
}
function point(x,y){
  return {x:Math.round(limits(x,cardWidth/2+20,100000)),y:Math.round(limits(y,99,100000))};
}
function place(next,root,path,pos){
  const key=layoutKey(root);
  return {...next,fitGraph:false,layouts:{...next.layouts,[key]:{...next.layouts?.[key],[path]:point(pos.x,pos.y)}}};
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
function arrowInk(link){
  return Number.isInteger(link.colorSlot)?palette()[link.colorSlot]||'#9ba5b3':'#9ba5b3';
}
// Fan out endpoints on the side facing the other song. Reserve room for
// the + control and give reciprocal transitions separate attachment points.
function assignPorts(){
  for(const n of board.nodes){n.ports=[[],[],[],[]];n.h=n.el.offsetHeight/2}
  for(const e of board.edges){
    const {a,b}=e,dx=b.x-a.x,dy=b.y-a.y;
    const horizontal=Math.abs(dx)>=276 && (Math.abs(dx)<=column||Math.abs(dx)>Math.abs(dy)*1.22);
    const side=horizontal?(dx>0?0:2):(dy>0?1:3);
    a.ports[side].push({e,key:'start',rank:horizontal?b.y:b.x});
    b.ports[(side+2)%4].push({e,key:'end',rank:horizontal?a.y:a.x});
  }
  for(const n of board.nodes)n.ports.forEach((ports,side)=>{
    const dx=[1,0,-1,0][side],dy=[0,1,0,-1][side];
    const span=dx?n.h-14:100;
    ports.sort((a,b)=>a.rank-b.rank);
    ports.forEach(({e,key},i)=>{
      let shift=(i-(ports.length-1)/2)*Math.min(38,2*span/Math.max(1,ports.length-1));
      const socket=side===0&&Math.abs(shift)<16?13:0;
      e[key]={x:n.x+dx*125+socket+(dy?shift:0),y:n.y+dy*n.h+(dx?shift:0),dx,dy};
    });
  });
}
const coords=p=>p.x+' '+p.y;
const away=(p,r)=>({x:p.x+p.dx*r,y:p.y+p.dy*r});
function rounded(points){
  const toward=(a,b)=>{
    const dist=Math.hypot(b.x-a.x,b.y-a.y),f=Math.min(.45,15/(dist||1));
    return {x:a.x+(b.x-a.x)*f,y:a.y+(b.y-a.y)*f};
  };
  let d='M'+coords(points[0]);
  for(let i=1;i<points.length-1;i++){
    const p=points[i];
    d+=' L'+coords(toward(p,points[i-1]))+' Q'+coords(p)+' '+coords(toward(p,points[i+1]));
  }
  return d+' L'+coords(points.at(-1));
}
function route(e){
  const {a,b,start:s,end:t}=e;
  const horizontal=!!s.dx;
  const gap=Math.abs(horizontal?s.x-t.x:s.y-t.y);
  const start=away(s,2),end=away(t,3);
  const bend=Math.min(110,gap*.48);
  const c=away(s,bend),d=away(t,bend);
  const obstacles=board.nodes.filter(n=>n!==a&&n!==b);
  const inside=(x,y)=>obstacles.some(n=>Math.abs(n.x-x)<139&&Math.abs(n.y-y)<n.h+10);
  const steps=Math.ceil(Math.hypot(s.x-t.x,s.y-t.y)/10);
  let blocked=false;
  for(let i=1;i<steps;i++){
    const u=i/steps,v=1-u;
    const axis=k=>v**3*s[k]+3*v*v*u*c[k]+3*v*u*u*d[k]+u**3*t[k];
    if(inside(axis('x'),axis('y'))){blocked=true;break}
  }
  if(!blocked)return 'M'+coords(start)+' C'+coords(c)+' '+coords(d)+' '+coords(end);
  // Search the gutters between cards for a short unobstructed detour.
  const p=away(s,Math.min(28,gap*.35)),q=away(t,Math.min(28,gap*.35));
  const pair=(u,v)=>horizontal?{x:u,y:v}:{x:v,y:u};
  const across=horizontal?'y':'x',along=horizontal?'x':'y';
  const lanes=new Set();
  for(const n of board.nodes){
    const r=horizontal?n.h+20:150;
    lanes.add(n[across]-r);lanes.add(n[across]+r);
  }
  const cost=l=>Math.abs(l-p[across])+Math.abs(l-q[across]);
  const ordered=[...lanes].filter(l=>l>5).sort((l,r)=>cost(l)-cost(r));
  let best,penalty=Infinity;
  for(const lane of ordered){
    const path=[p,pair(p[along],lane),pair(q[along],lane),q];
    let hits=0;
    for(let i=1;i<path.length;i++){
      const u=path[i-1],v=path[i];
      for(const n of board.nodes){
        if(Math.abs(n.x-limits(n.x,Math.min(u.x,v.x),Math.max(u.x,v.x)))<139&&
           Math.abs(n.y-limits(n.y,Math.min(u.y,v.y),Math.max(u.y,v.y)))<n.h+10)hits++;
      }
    }
    if(hits<penalty){best=path;penalty=hits}
    if(!hits)break;
  }
  return rounded([start,...best,end]);
}
function connector(e){
  const {a,b,link,end}=e,d=route(e);
  const active=a===board.root||b===board.root;
  const angle=Math.atan2(-end.dy,-end.dx)*180/Math.PI;
  const tip=away(end,2);
  const headScale=limits(Math.abs(end.dx?end.x-e.start.x:end.y-e.start.y)/22,.5,1);
  return `<g class="wire${active?' active':''}" data-link="${esc(link.id)}" style="color:${arrowInk(link)}"><title>${esc(a.song.title+' → '+b.song.title+' · '+(link.note||'Edit transition'))}</title>
    <path d="${d}" stroke="transparent" stroke-width="18" fill="none"/>
    <path class="shaft" d="${d}" stroke="currentColor" fill="none"/>
    <path class="head" transform="translate(${coords(tip)}) rotate(${angle}) scale(${headScale})" d="M0 0 L-15 -8 L-12 0 L-15 8 Z" fill="currentColor"/></g>`;
}
function wires(){
  assignPorts();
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
  const note=edge=>`<button style="--inkArrow:${arrowInk(edge)}" class="note ${edge.to===data.current?'before':'after'}" data-link="${esc(edge.id)}" title="${esc(edge.note||'Edit transition')}">${esc(edge.note||'Edit transition')}</button>`;
  return `<div class="node ${songTint(s)?'tinted':''} ${source?'root':''}" data-index="${n.index}"  style="${songTint(s)}left:${n.x}px;top:${n.y}px">
    <button class="track" data-song="${esc(s.id)}" title="${esc(nameOf(s))} · Drag to move · Right-click for song color">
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

// Keep each connected group together. Start near an end of the group,
// preferring songs with no incoming transitions, then order each column
// by the positions of its neighbors in the preceding and following columns.
function layers(start){
  const seen=new Set([start]),levels=[[start]];
  for(const layer of levels){
    const next=[];
    for(const n of layer)for(const other of n.neighbors){
      if(!seen.has(other)){seen.add(other);next.push(other)}
    }
    if(next.length)levels.push(next);
  }
  return levels;
}
function component(seed){
  const initial=layers(seed),members=initial.flat();
  const sources=members.filter(n=>!n.inputs);
  const candidates=sources.length?sources:[members.sort((a,b)=>(b.outputs-b.inputs)-(a.outputs-a.inputs)||b.outputs-a.outputs)[0]];
  let levels=[];
  for(const s of candidates.slice(0,24)){
    const test=layers(s);
    if(test.length>levels.length)levels=test;
  }
  for(let pass=0;pass<5;pass++){
    const order=pass%2?[...levels].reverse():levels;
    let previous=new Map();
    for(const layer of order){
      for(const n of layer){
        const ranks=[...n.neighbors].filter(v=>previous.has(v)).map(v=>previous.get(v));
        n.rank=ranks.length?ranks.reduce((a,b)=>a+b,0)/ranks.length:layer.indexOf(n);
      }
      layer.sort((a,b)=>a.rank-b.rank);
      previous=new Map(layer.map((n,i)=>[n,i]));
    }
  }
  return levels;
}
function arrangeSongs(nodes,aspect=1.65){
  if(!nodes.length)return;
  const seen=new Set(),groups=[];
  for(const n of nodes){
    if(seen.has(n))continue;
    const levels=component(n);
    for(const layer of levels)for(const member of layer)seen.add(member);
    groups.push(levels);
  }
  groups.sort((a,b)=>b.flat().length-a.flat().length);
  // Try several shelf widths and keep the arrangement that best fills the window.
  const ideal=Math.sqrt(nodes.length*aspect*rowHeight/column);
  let best;
  for(let cols=Math.max(2,Math.floor(ideal*.7));cols<=Math.ceil(ideal*1.8)+1;cols++){
    const positions=[],floor=Array(cols).fill(0);
    let turnCost=0,folds=0;
    for(const levels of groups){
      const span=Math.min(cols,levels.length);
      let left=0,top=Infinity;
      for(let i=0;i<=cols-span;i++){
        const y=Math.max(...floor.slice(i,i+span));
        if(y<top){top=y;left=i}
      }
      let y=top;
      // Prefer a turn through a single song. Give that song its own
      // column between the runs so the branches never stack at the bend.
      let j=0,reverse=false,inset=0;
      while(j<levels.length){
        const capacity=cols-inset;
        let end=Math.min(j+capacity,levels.length);
        let pivot=false;
        if(end<levels.length){
          folds++;
          let cost=Infinity,endCandidate=end;
          for(let cut=end;cut>=Math.max(j+2,end-3);cut--){
            const before=levels[cut-1].length,after=levels[cut].length;
            const canTurn=before===1&&after>1&&cols>=3;
            const congestion=canTurn?0:(before+after-2)*200;
            const penalty=congestion+35*(end-cut);
            if(penalty<cost){cost=penalty;pivot=canTurn;endCandidate=cut}
          }
          turnCost+=cost;
          end=endCandidate;
        }
        const band=levels.slice(j,end-(pivot?1:0));
        const rows=Math.max(...band.map(l=>l.length));
        const start=pivot?cols-band.length-1:inset;
        band.forEach((layer,k)=>layer.forEach((n,r)=>{
          const x=left+(reverse?cols-1-start-k:start+k);
          positions.push({n,x:165+column*x,y:120+y+rowHeight*(r+(rows-layer.length)/2)});
        }));
        y+=rows*rowHeight+40;
        if(pivot){
          const x=left+(reverse?0:cols-1);
          const nextRows=Math.max(...levels.slice(end,end+cols-1).map(l=>l.length));
          const center=y-rowHeight/2-20+(nextRows-rows)*rowHeight/4;
          positions.push({n:levels[end-1][0],x:165+column*x,y:120+center});
        }
        reverse=!reverse;
        inset=pivot?1:0;
        j=end;
      }
      floor.fill(y+36,left,left+span);
    }
    const width=Math.max(...positions.map(p=>p.x))+165,height=Math.max(...positions.map(p=>p.y))+120;
    const score=Math.max(width/aspect,height)+.08*(width/aspect+height)+folds*65+turnCost;
    if(!best||score<best.score)best={score,positions};
  }
  for(const {n,x,y} of best.positions)Object.assign(n,{x,y});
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
  if(nodes.some(n=>!Number.isFinite(layout[n.path]?.x)||!Number.isFinite(layout[n.path]?.y)))arrangeSongs(nodes);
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
  $('arrange').disabled=!nodes.length;
  if(lastMove?.message==='Graph arranged')$('undoMove').textContent='Undo arrange';
  scaleBoard(z,nodes.length>0&&nodes.length<=14&&!Object.keys(layout).length&&(!previous||nodes.length!==previous.nodes.length));wires();
  if(previous&&previous.nodes.length===nodes.length){
    map.scrollLeft=oldX;map.scrollTop=oldY;
  }else if(nodes.length>14)locateSong(data.current);
  if(lastMove?.fit||(!previous&&data.fitGraph&&nodes.length)){
    scaleBoard(1,true);
    if(lastMove)delete lastMove.fit;
  }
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
  if(pending||!board?.nodes.length)return;
  const map=$('map');
  arrangeSongs(board.nodes,map.clientWidth/Math.max(1,map.clientHeight));
  const master=Object.fromEntries(board.nodes.map(n=>[n.path,point(n.x,n.y)]));
  saveGraph({...data,fitGraph:true,layouts:{...data.layouts,master}},'Graph arranged');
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
