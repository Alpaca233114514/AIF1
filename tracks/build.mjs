import {readFile,writeFile} from 'node:fs/promises'
import {Vector3 as V} from 'three'
import {makeModel} from './model.mjs'

const specs = [
  {id:'shanghai',cn:'上海',code:'cn-2004',sectors:[1430,1569,2452],laps:56,shift:392,sigma:11,
    turns:[600,795,906,1022,1180,1587,2035,2340,2554,2664,3144,3228,3490,4798,4883,5170],
    profile:[[0,3,16],[420,4,15],[830,9,13],[1120,7,14],[1570,1,14],[2120,5,15],[2540,8,14],[3060,3,14],[3450,6,16],[3760,3,15],[4430,0,14],[4830,1,16],[5190,3,15]]},
  {id:'monaco',cn:'摩纳哥',code:'mc-1929',sectors:[1051,1419,867],laps:78,shift:855,sigma:4.6,
    turns:[170,565,756,866,1096,1220,1307,1398,1700,2060,2083,2113,2340,2495,2542,2664,2690,2880,2978],
    profile:[[0,3,10.6],[160,5,11],[380,19,10],[640,36,10.5],[795,42,11],[915,39,10.5],[1080,29,9.5],[1225,19,9],[1390,8,10],[1690,5,11],[2070,1,10],[2330,2,10],[2580,0,10.5],[2860,1,9.2],[3050,2,10]]},
  {id:'barcelona',cn:'巴塞罗那',code:'es-1991',sectors:[1619,1765,1273],laps:66,shift:100,sigma:8,
    turns:[814,924,1210,1725,2106,2310,2536,2640,2900,3480,3601,3785,4050,4330],
    profile:[[0,19,15],[320,15,15],[810,2,13],[1010,5,13],[1530,26,14],[1750,23,13],[2090,9,12],[2480,0,12],[2840,22,13],[3080,29,13],[3510,14,14],[3810,21,13],[4090,25,13],[4370,21,14]]},
  {id:'miami',cn:'迈阿密',code:'us-2022',sectors:[1866,1730,1816],laps:57,shift:85,sigma:6.7,
    turns:[337,431,540,1080,1238,1390,1606,1698,2134,2560,3077,3211,3334,3413,3446,3530,4846,5025,5263],
    profile:[[0,1,15],[360,1,14],[720,2,13],[1300,1,13],[1720,0,14],[2300,1,15],[3070,2,13],[3250,3,12],[3400,6,11],[3510,3,11],[3700,0,14],[4350,1,14],[4880,1,14],[5200,1,14]]}
]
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
for(const spec of specs){
  const root=path=>new URL(path,import.meta.url)
  const src=JSON.parse(await readFile(root('source/'+spec.code+'.geojson'))).features[0]
  const track=build(src,spec)
  const model=makeModel(track)
  await writeFile(root(spec.id+'.json'),JSON.stringify(track))
  await writeFile(root(spec.id+'.glb'),model)
  console.log(track.id,track.samples.length,'samples, min radius', (1/Math.max(...track.samples.map(row=>Math.abs(row[8])))).toFixed(1),'m, GLB',model.length)
}
