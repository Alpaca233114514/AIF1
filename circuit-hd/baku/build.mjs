import {readFile,writeFile} from 'node:fs/promises'
import {Vector3 as V} from 'three'

// 沿用 tracks/build.mjs 的等弧长采样，HD 独立生成。 Same arc-length sampler, HD only.
const at=(a,i)=>a[(i%a.length+a.length)%a.length]
const round=v=>+v.toFixed(5)
function measure(path){
  const lengths=[0]
  path.forEach((p,i)=>lengths.push(lengths[i]+p.distanceTo(at(path,i+1))))
  const length=lengths.at(-1)
  function get(s){
    s=(s%length+length)%length
    let a=0,b=path.length
    while(b-a>1){
      const j=(a+b)>>1
      if(lengths[j]<=s)a=j
      else b=j
    }
    return path[a].clone().lerp(at(path,b),(s-lengths[a])/(lengths[b]-lengths[a]))
  }
  return {length,get}
}
function build(source,spec){
  const {id,cn,code,sectors,turns,laps,shift,sigma,profile}=spec
  const coords=source.geometry.coordinates.slice(0,-1)
  const [lon,lat]=coords[0], phi=lat*Math.PI/180
  const den=1-0.00669438*Math.sin(phi)**2
  const raw=measure(coords.map(([x,z])=>new V((x-lon)*111319.49*Math.cos(phi)/Math.sqrt(den),0,(lat-z)*110574.28/den**1.5)))
  const length=sectors.reduce((a,b)=>a+b)
  // 平滑前按距离采样，避免长直道牵动相邻发卡弯。 Smooth in distance space to preserve hairpins.
  const path=Array.from({length},(_,i)=>raw.get((i-shift)*raw.length/length))
  const smooth=path.map((_,i)=>{
    const q=new V()
    let sum=0
    for(let j=-Math.ceil(4*sigma);j<=4*sigma;j++){
      const w=Math.exp(-.5*(j/sigma)**2)
      q.addScaledVector(at(path,i+j),w)
      sum+=w
    }
    return q.divideScalar(sum)
  })
  const planar=measure(smooth)
  const levels=[...profile,[length,...profile[0].slice(1)]]
  function interpolate(s,col){
    const k=levels.findIndex(p=>p[0]>s)
    const a=levels[k-1],b=levels[k]
    return a[col]+(b[col]-a[col])*(.5-.5*Math.cos(Math.PI*(s-a[0])/(b[0]-a[0])))
  }
  const n=Math.ceil(length/2), ds=length/n
  let line=Array.from({length:n},(_,i)=>{
    const p=planar.get(i*planar.length/n)
    p.y=interpolate(i*ds,1)
    return p
  })
  const origin=line[0].clone()
  line.forEach(p=>p.sub(origin))
  for(let pass=0;pass<4;pass++){
    const m=measure(line), scale=length/m.length
    line=line.map((_,i)=>m.get(i*m.length/n).multiplyScalar(scale))
  }
  const samples=line.map((p,i)=>{
    const prev=at(line,i-1),next=at(line,i+1)
    const t=next.clone().sub(prev).normalize()
    const left=new V(t.z,0,-t.x).normalize()
    const curvature=next.clone().add(prev).addScaledVector(p,-2).dot(left)/ds**2
    const half=interpolate(i*ds,2)/2
    return [i*ds,...p.toArray(),...t.toArray(),half,curvature].map(round)
  })
  const grid=Array.from({length:22},(_,i)=>({seat:i,s:-8*(i+1),left:(i%2?-1:1)*2.15}))
  // 连弯按相邻弯心距离收窄门距。 Keep gates ordered through tight chicanes.
  const checkpoints=turns.flatMap((s,i)=>{
    const entry=s-Math.min(35,(s-(turns[i-1]??0))*.3)
    const exit=s+Math.min(30,((turns[i+1]??length)-s)*.3)
    return [entry,s,exit].map((pos,j)=>{
      const u=round(pos)/ds,k=Math.floor(u)
      const halfWidth=round(samples[k][7]+(at(samples,k+1)[7]-samples[k][7])*(u-k))
      return {turn:i+1,phase:['entry','apex','exit'][j],s:round(pos),halfWidth}
    })
  })
  return {format:'AIF1/1',id,cn,name:source.properties.Name,source:code,length,sectors,laps,turns,checkpoints,grid,
    axes:'m: +X east, +Y up, -Z north. Origin at timing line. Positive offset left.',
    estimates:'Approximate elevation, width, turns, grid and timing line. No banking.',
    columns:['s','x','y','z','tx','ty','tz','halfWidth','curvatureLeft'],samples}
}

const spec={id:'baku',cn:'巴库',code:'az-2016',sectors:[2033,2025,1945],laps:51,shift:129,sigma:4.8,
  turns:[310,650,1524,1756,2078,2138,2534,2734,2754,2788,2835,2900,3299,3516,3755,4113,4319,4550,4710,5050],
  profile:[[0,0,14],[310,.4,13],[650,1,12],[1524,1.6,13],[1752,1,11.5],[2078,.5,11],
    [2138,.4,10],[2170,.3,8.2],[2506,.6,8.2],[2534,1,11],[2690,3,10.8],[2734,4,7.6],[2755,5,7.6],[2790,7,8.2],
    [2840,10,8.7],[2903,14,10],[3070,21,11.5],[3300,26.8,12],[3520,23,11],[3750,13,10],
    [4113,1.4,13],[4310,.6,12],[4550,.3,11],[4710,.1,9.8],[4730,.1,8.4],[5060,0,8.4],[5180,0,12],[5550,0,14]]}
const raw=JSON.parse(await readFile(new URL('az-2016.geojson',import.meta.url)))
const track=build(raw.features[0],spec)
await writeFile(new URL('baku.json',import.meta.url),JSON.stringify(track),{flag:'wx'})
