// Camelot pitch classes, indexed from 1A (Ab minor) and 1B (B major).
const wheel={A:[8,3,10,5,0,7,2,9,4,11,6,1],B:[11,6,1,8,3,10,5,0,7,2,9,4]};
function camelot(raw){
  const name=String(raw||'').trim().replace(/♭/g,'b').replace(/♯/g,'#').replace(/\s+/g,'');
  const code=name.match(/^0?([1-9]|1[012])([ab])$/i);
  if(code)return Number(code[1])+code[2].toUpperCase();
  const match=name.match(/^([a-g])([#b]?)(maj(?:or)?|min(?:or)?|m)?$/i);
  if(!match)return '';
  const pitch=({C:0,D:2,E:4,F:5,G:7,A:9,B:11}[match[1].toUpperCase()]+(match[2]==='#'?1:match[2]?-1:0)+12)%12;
  const side=match[3]==='m'||/^min/i.test(match[3])?'A':'B';
  return (wheel[side].indexOf(pitch)+1)+side;
}
function fit(a,b){
  const x=camelot(a.key),y=camelot(b.key);
  let harmony='Key unknown',tone='unknown';
  if(x&&y){
    const gap=Math.abs(parseInt(x)-parseInt(y));
    if(x===y){harmony='Same key';tone='close'}
    else if(!gap){harmony='Relative keys';tone='close'}
    else if([1,11].includes(gap)&&x.at(-1)===y.at(-1)){harmony='Neighboring keys';tone='close'}
    else {harmony='Distant keys';tone='far'}
  }
  if(!(Number(a.bpm)>0&&Number(b.bpm)>0))return {x,y,harmony,tone,pace:'Tempo unknown',tempo:'unknown'};
  const ratio=a.bpm/b.bpm,scale=[1,2,.5].sort((i,j)=>Math.abs(Math.log(ratio/i))-Math.abs(Math.log(ratio/j)))[0];
  const pct=100*(ratio/scale-1);
  const pace=(scale===1?'':scale===2?'2× · ':'½× · ')+(Math.abs(pct)<.005?'Same tempo':(pct>0?'+':'')+pct.toFixed(2)+'%');
  return {x,y,harmony,tone,pace,tempo:Math.abs(pct)<=3.000001?'close':Math.abs(pct)<=8.000001?'medium':'far'};
}

// Local DSP. Estimate beat period from transient energy and independently
// estimate pitch-class distributions from spectral peaks in overlapping frames.
function estimateBeat(samples,rate){
  const hop=Math.round(rate*.005),fps=rate/hop;
  const n=Math.floor(samples.length/hop),env=new Float64Array(n);
  let peak=0;
  const size=512,win=Float64Array.from({length:size},(_,i)=>.5-.5*Math.cos(2*Math.PI*i/size));
  const real=new Float64Array(size),imag=new Float64Array(size),last=new Float64Array(size/2);
  for(let i=0;i*hop+size<=samples.length;i++){
    for(let j=0;j<size;j++)real[j]=samples[i*hop+j]*win[j];
    imag.fill(0);spectrum(real,imag);
    for(let j=1;j<size/2;j++){
      const x=Math.log1p(Math.sqrt(real[j]**2+imag[j]**2)*3);
      env[i]+=Math.max(0,x-last[j]-.015);
      last[j]=x;
    }
    if(i<2)env[i]=0;
    peak=Math.max(peak,env[i]);
  }
  const threshold=env.reduce((x,y)=>x+y,0)/n*1.5;
  for(let i=0;i<n;i++)env[i]=Math.max(0,env[i]-threshold);
  if(n<fps*5||peak<.02)return null;
  const flux=new Float64Array(n);
  let power=0;
  for(let i=2;i<n-2;i++){
    flux[i]=(env[i-2]+2*env[i-1]+3*env[i]+2*env[i+1]+env[i+2])/9;
    power+=flux[i]**2;
  }
  const corr=new Float64Array(Math.ceil(fps*4.2));
  for(let lag=1;lag<corr.length;lag++){
    let dot=0;
    for(let j=lag;j<n;j++)dot+=flux[j]*flux[j-lag];
    corr[lag]=dot/(power||1)*n/(n-lag);
  }
  const at=x=>corr[Math.floor(x)]*(1-x%1)+corr[Math.ceil(x)]*(x%1);
  let best=0,bpm=0;
  for(let k=6000;k<=19000;k+=2){
    const t=6000*fps/k;
    const score=(at(t)+.65*at(2*t)+.45*at(3*t)+.35*at(4*t))*(1-.10*Math.abs(Math.log2(k/12200)));
    if(score>best){best=score;bpm=k/100}
  }
  if(best<.45)return null;
  let ambiguous=false;
  if(bpm<=95){
    const half=30*fps/bpm;
    // An alternating backbeat can correlate more strongly one bar apart.
    // Prefer the faster pulse only if both odd subdivisions repeat.
    const ratio=Math.min(at(half)/at(2*half),at(3*half)/at(4*half));
    if(ratio>(bpm<81?.24:.90)){
      bpm*=2;
      ambiguous=ratio<.85;
    }
  }
  // Sub-frame parabolic refinement at several multiples of the pulse.
  let num=0,den=0;
  for(let k=1;k<=4;k++){
    const pos=k*60*fps/bpm;
    let i=Math.round(pos);
    for(let j=i-2;j<=Math.round(pos)+2;j++)if(corr[j]>corr[i])i=j;
    const curvature=2*corr[i]-corr[i-1]-corr[i+1];
    if(curvature<1e-5)continue;
    const lag=i+(corr[i+1]-corr[i-1])/(2*curvature);
    num+=k*lag*corr[i];den+=k*k*corr[i];
  }
  if(!den)return null;
  let period=num/den;
  // Refine across the full clip, using the dominant phase to exclude offbeats.
  for(let pass=0;pass<2;pass++){
    let cs=0,sn=0;
    for(let i=0;i<n;i++){cs+=flux[i]*Math.cos(2*Math.PI*i/period);sn+=flux[i]*Math.sin(2*Math.PI*i/period)}
    const phase=Math.atan2(sn,cs)/(2*Math.PI);
    let weight=0,x=0,y=0,xx=0,xy=0;
    for(let i=0;i<n;i++){
      const k=Math.round(i/period-phase);
      if(Math.abs(i/period-phase-k)>.10)continue;
      const w=flux[i];
      weight+=w;x+=w*k;y+=w*i;xx+=w*k*k;xy+=w*i*k;
    }
    const refined=(weight*xy-x*y)/(weight*xx-x*x);
    if(Math.abs(refined-period)<period*.02)period=refined;
  }
  return {bpm:60*fps/period,strength:best,ambiguous};
}
function spectrum(re,im){
  const n=re.length;
  for(let i=1,j=0;i<n;i++){
    let bit=n>>1;
    while(j&bit){j^=bit;bit>>=1}
    j|=bit;
    if(i<j){const x=re[i];re[i]=re[j];re[j]=x}
  }
  for(let size=2;size<=n;size*=2){
    const c=Math.cos(-2*Math.PI/size),s=Math.sin(-2*Math.PI/size);
    for(let start=0;start<n;start+=size){
      let x=1,y=0;
      for(let a=start;a<start+size/2;a++){
        const b=a+size/2,real=x*re[b]-y*im[b],imag=y*re[b]+x*im[b];
        re[b]=re[a]-real;im[b]=im[a]-imag;re[a]+=real;im[a]+=imag;
        const u=x*c-y*s;y=x*s+y*c;x=u;
      }
    }
  }
}
function chroma(samples,rate){
  const n=4096,window=Float64Array.from({length:n},(_,i)=>.5-.5*Math.cos(2*Math.PI*i/n));
  const r=new Float64Array(n),im=new Float64Array(n),bins=new Float64Array(12);
  const lo=Math.ceil(54*n/rate),end=Math.floor(1850*n/rate);
  for(let start=0;start+n<=samples.length;start+=1024){
    for(let j=0;j<n;j++)r[j]=samples[start+j]*window[j];
    im.fill(0);spectrum(r,im);
    let max=0;
    for(let i=lo-1;i<=end+1;i++){
      r[i]=Math.sqrt(r[i]*r[i]+im[i]*im[i]);max=Math.max(max,r[i]);
    }
    if(max<.05)continue;
    for(let i=lo;i<=end;i++){
      if(r[i]<max*.07||r[i]<=r[i-1]||r[i]<r[i+1])continue;
      const hz=(i+.5*(r[i+1]-r[i-1])/(2*r[i]-r[i-1]-r[i+1]))*rate/n;
      const pitch=69+12*Math.log2(hz/440),note=Math.round(pitch);
      bins[note%12]+=Math.pow(r[i]/max,.72)*Math.exp(-6*(pitch-note)**2)*(hz<200?1.15:1);
    }
  }
  return bins;
}
function keyEstimate(bins){
  const total=bins.reduce((x,y)=>x+y,0);
  if(total<10||bins.filter(v=>v>total*.055).length<3)return null;
  const scores=[];
  const profiles={B:[6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88],A:[6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17]};
  for(const [side,p] of Object.entries(profiles)){
    const mean=p.reduce((a,b)=>a+b)/12;
    for(let root=0;root<12;root++){
      let dot=0,xx=0,yy=0;
      for(let j=0;j<12;j++){
        const a=p[j]-mean,b=bins[(root+j)%12]/total-1/12;
        dot+=a*b;xx+=a*a;yy+=b*b;
      }
      scores.push({key:wheel[side].indexOf(root)+1+side,score:dot/Math.sqrt(xx*yy||1)});
    }
  }
  scores.sort((a,b)=>b.score-a.score);
  const best=scores[0];
  return best.score>.52?{...best,margin:best.score-scores[1].score}:null;
}
async function analyze(samples,rate,stop){
  const length=Math.min(samples.length,Math.floor(rate*30)),sections=Math.min(3,Math.max(1,Math.floor(samples.length/length)));
  const beats=[],keys=[],sum=new Float64Array(12);
  for(let i=0;i<sections;i++){
    if(stop())return {};
    const start=Math.floor((samples.length-length)*(i+.5)/sections),clip=samples.subarray(start,start+length);
    const beat=estimateBeat(clip,rate),bins=chroma(clip,rate);
    if(beat)beats.push(beat);
    keys.push(keyEstimate(bins)?.key);
    bins.forEach((v,j)=>sum[j]+=v);
    await new Promise(resolve=>setTimeout(resolve,0));
  }
  const result=keyEstimate(sum);
  beats.sort((a,b)=>a.bpm-b.bpm);
  const beat=beats[Math.floor(beats.length/2)];
  return {bpm:beat?String(+beat.bpm.toFixed(2)):'',key:result?.key||'',
    bpmSource:beat?(sections>1&&beats.length===sections&&beats.every(b=>Math.abs(b.bpm-beat.bpm)<.35&&!b.ambiguous&&b.strength>.95)?'Audio · steady':'Audio · review'):'',
    keySource:result?(result.margin>.12&&sections>1&&keys.every(k=>k===result.key)?'Audio · consistent':'Audio · review'):''};
}
