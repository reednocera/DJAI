// US Letter landscape in PDF points. Both print paths use the same SVG pages.
const paperWidth=792,paperHeight=612;
function makeSheets(mode){
  const pages=[],nodes=board.nodes,pen=document.createElement('canvas').getContext('2d');
  const ink='#18212e',dim='#47576a',rule='#d9dfe5';
  const mark=(x,y,color,r=4)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${color}" stroke="#47576a" stroke-width=".6"/>`;
  const text=(x,y,value,size=12,bold=false,color=ink,anchor='start')=>
    `<text x="${x}" y="${y}" font-size="${size}" font-weight="${bold?700:400}" fill="${color}" text-anchor="${anchor}">${esc(value)}</text>`;
  const line=y=>`<path d="M32 ${y} H760" stroke="${rule}"/>`;
  const tint=s=>songTint(s)?palette(true)[s.colorSlot]:'#fff';
  const meta=s=>[s.bpm?s.bpm+' BPM':'— BPM',s.key||'—'].join('  ·  ');
  function wrap(value,width,size,bold=false){
    pen.font=(bold?'bold ':'')+size+'px Arial, sans-serif';
    const lines=[];
    for(const para of String(value).split(/\r?\n/)){
      let part='';
      for(const word of para.split(/\s+/)){
        if(part&&pen.measureText(part+' '+word).width>width){lines.push(part);part=''}
        if(part)part+=' ';
        for(const ch of word){
          if(pen.measureText(part+ch).width>width){lines.push(part);part=''}
          part+=ch;
        }
      }
      lines.push(part);
    }
    return lines;
  }
  const page=heading=>{
    const p={body:text(32,43,'Cuebranch',20,true)+text(760,42,heading,14,true,ink,'end')+line(56)};
    pages.push(p);return p;
  };
  if(mode!=='notes'){
    const p=page('Master graph');
    const x0=Math.min(...nodes.map(n=>n.x))-163,y0=Math.min(...nodes.map(n=>n.y))-115;
    const w=Math.max(...nodes.map(n=>n.x))+163-x0,h=Math.max(...nodes.map(n=>n.y))+115-y0;
    const z=Math.min(1.25,726/w,489/h);
    let graph='';
    for(const e of board.edges){
      const color=e.link.colorSlot>=0?arrowInk(e.link):'#536174';
      const end=e.end,angle=Math.atan2(-end.dy,-end.dx)*180/Math.PI;
      graph+=`<path d="${route(e)}" fill="none" stroke="${color}" stroke-width="4"/>
      <path transform="translate(${coords(away(end,2))}) rotate(${angle})" fill="${color}" d="M0 0 L-17 -9 L-17 9 Z"/>`;
    }
    for(const n of nodes){
      const s=n.song;
      const title=wrap(s.title,213,19,true),artist=wrap(s.artist||'',210,15);
      const short=(lines,i)=>lines.length>i+1?lines[i].slice(0,-1)+'…':lines[i];
      const top=title.length>1?-32:-21;
      graph+=`<g transform="translate(${n.x} ${n.y})"><rect x="-125" y="-64" width="250" height="128" rx="10" fill="white" stroke="#647487" stroke-width="2"/>`;
      if(songTint(s))graph+=`<rect x="-122" y="-58" width="9" height="116" rx="4" fill="${tint(s)}"/>`;
      graph+=text(-103,top,title[0],19,true);
      if(title.length>1)graph+=text(-103,top+21,short(title,1),19,true);
      graph+=text(-103,14,short(artist,0),15,false,dim)+text(-103,43,meta(s),16,true)+'</g>';
    }
    p.body+=`<g transform="translate(${396-z*(x0+w/2)} ${312-z*(y0+h/2)}) scale(${z})">${graph}</g>`;
  }
  if(mode!=='map'){
    const byTitle=(a,b)=>a.title.localeCompare(b.title)||String(a.artist||'').localeCompare(String(b.artist||''));
    const outgoing=new Map(nodes.map(n=>[n.path,[]]));
    for(const e of board.edges)outgoing.get(e.a.path).push(e);
    let p,y;
    const next=()=>{p=page('Live cues   /   A–Z');y=82};
    next();
    for(const s of nodes.map(n=>n.song).sort(byTitle)){
      const header=continued=>{
        const title=wrap(nameOf(s)+(continued?'  (continued)':''),545,15,true);
        p.body+=mark(39,y-5,tint(s),5)+text(758,y,meta(s),12,true,ink,'end');
        for(const part of title){p.body+=text(52,y,part,15,true);y+=18}
        y+=3;
      };
      const notes=[s.notes,s.comment].filter(Boolean).join('\n');
      const links=outgoing.get(s.id).sort((a,b)=>byTitle(a.b.song,b.b.song));
      const rows=links.map(e=>{
        const target=e.b.song;
        return {color:arrowInk(e.link),meta:meta(target),title:wrap(nameOf(target),505,13,true),note:e.link.note};
      });
      if(notes||!rows.length)rows.unshift({note:notes||'No outgoing transitions'});
      const height=r=>17*(r.title?.length||0)+16*(r.note?wrap(r.note,645,12).length:0)+8;
      const total=rows.reduce((h,r)=>h+height(r),0)+18*wrap(nameOf(s),545,15,true).length+20;
      if(y>82&&y+(total<470?total:100)>565)next();
      header(false);
      for(const row of rows){
        if(y+Math.min(height(row),140)>563){next();header(true)}
        if(row.title){
          p.body+=mark(60,y-4,row.color)+text(72,y,'→',14,true)+text(758,y,row.meta,12,false,dim,'end');
          for(const part of row.title){
            if(y>560){next();header(true)}
            p.body+=text(94,y,part,13,true);y+=17;
          }
        }
        if(row.note)for(const part of wrap(row.note,645,12)){
          if(y>560){next();header(true);if(row.title){p.body+=text(94,y,'→ '+row.title[0]+' …',12,true);y+=18}}
          p.body+=text(row.title?94:52,y,part,12,false,dim);y+=16;
        }
        y+=8;
      }
      p.body+=line(y-3);y+=20;
    }
  }
  return pages.map((p,i)=>`<svg xmlns="http://www.w3.org/2000/svg" width="792" height="612" viewBox="0 0 792 612" font-family="Arial, sans-serif"><rect width="792" height="612" fill="white"/>${p.body}${line(574)}${text(32,593,nodes.length+' songs   /   '+board.edges.length+' transitions',10,false,dim)}${text(760,593,(i+1)+' / '+pages.length,10,true,dim,'end')}</svg>`);
}
function openPrint(){
  if(!ready||pending||$('modal').open)return;
  if(!board?.nodes.length)return graphNotice('Place a song on the graph first.');
  show('Print / PDF',`<label>Include<select name="pages"><option value="both">Graph and live cues</option><option value="map">Graph only</option><option value="notes">Live cues only</option></select></label>
    <small class="comment">The graph includes every card on your map. Live cues list each song, its notes and its outgoing transitions in alphabetical order.</small>
    ${bridge?'<label>Output<select name="output"><option value="save">Save as PDF</option><option value="print">Print…</option></select></label>':'<small>Choose Save as PDF in the print dialog to keep a copy.</small>'}`,f=>{
      const pages=makeSheets(f.get('pages'));
      $('modal').close();
      if(bridge)bridge.postMessage({sheets:pages,output:f.get('output')});
      else{
        $('paper').innerHTML=pages.join('');
        window.print();
      }
    });
  $('save').textContent=bridge?'Continue':'Print…';
}
$('printMap').onclick=openPrint;
if(!bridge){
  window.addEventListener('beforeprint',()=>{
    if(!$('paper').childElementCount&&board?.nodes.length)$('paper').innerHTML=makeSheets('both').join('');
  });
  window.addEventListener('afterprint',()=>$('paper').replaceChildren());
}
