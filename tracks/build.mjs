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
    profile:[[0,1,15],[360,1,14],[720,2,13],[1300,1,13],[1720,0,14],[2300,1,15],[3070,2,13],[3250,3,12],[3400,6,11],[3510,3,11],[3700,0,14],[4350,1,14],[4880,1,14],[5200,1,14]]},
  {id:'monza',cn:'蒙扎',code:'it-1922',sectors:[1909,1823,2061],fixedHeight:true,laps:53,shift:302,sigma:13,
    turns:[926,958,1390,2139,2176,2560,2870,3942,4030,4130,5160],
    profile:[[0,4,15],[915,8,13],[1440,10,13],[2120,12,12],[2590,12.8,12],[2880,11,12],[3540,0,13],[3960,8,13],[4170,9,13],[5140,1,14],[5520,2,15]]},
  {id:'silverstone',cn:'银石',code:'gb-1948',sectors:[1823,2464,1604],fixedHeight:true,laps:52,shift:2799,sigma:16,
    turns:[382,610,870,1000,1205,1933,2140,2500,3080,3585,3689,3855,4011,4155,5035,5495,5565,5739],
    profile:[[0,6,15],[315,8,15],[730,7,14],[1140,5,14],[1800,2,15],[2200,4,14],[2910,9,15],[3510,11.3,14],[4060,8,14],[5035,9,15],[5495,0,14],[5720,2,14]]},
  {id:'suzuka',cn:'铃鹿',code:'jp-1962',sectors:[2184,2526,1097],fixedHeight:true,laps:53,shift:232,sigma:12,
    turns:[697,850,1108,1214,1390,1570,1778,2294,2460,2775,2910,3200,3810,4000,4980,5398,5450,5560],
    profile:[[0,15,15],[740,0,14],[1100,6,13],[1580,17,13],[2100,31,13],[2460,16,12],[2620,15,13],[2920,23,13],[3400,32,14],[3780,36,13],[4120,40.4,13],[4580,23,14],[4890,28,14],[5070,27,14],[5440,25,13],[5620,20,14]]},
  {id:'spa',cn:'斯帕',code:'be-1925',sectors:[2254,2820,1930],fixedHeight:true,laps:44,shift:120,sigma:16,
    turns:[368,1027,1120,1255,2404,2466,2635,3030,3270,3800,4040,4500,4670,4950,5124,5900,6190,6732,6790],
    profile:[[0,58,15],[370,65,14],[980,24,14],[1320,61,14],[1650,72,14],[2410,99,13],[2640,102.2,13],[3070,84,13],[3280,72,13],[3810,32,14],[4060,34,14],[4510,27,13],[4670,19,13],[4960,4,13],[5120,0,14],[5610,16,14],[6180,38,14],[6750,52,14]]},
  {id:'abudhabi',cn:'阿布扎比',code:'ae-2009',sectors:[1203,2349,1729],fixedHeight:true,laps:58,shift:70,sigma:14,
    pitUnderpass:{drop:6.4,down:166,portal:261,crossStart:270,crossEnd:390,open:389,up:460},
    turns:[332,580,788,974,1412,2601,2661,2833,3655,4049,4181,4313,4425,4539,4839,5063],
    profile:[[0,2,15],[415,2,15],[680,9,15],[870,10,14],[1408,4,18],[2500,1,15],[2900,2,14],[3650,0,17],[4060,2,14],[4600,3,14],[5050,2,15]]}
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
  // 拉宽 La Source 发卡弯，避免内侧护栏折返。 Spread the two legs to keep the inside barrier continuous.
  if(id==='spa')path.forEach((p,i)=>{
    const t=(i-365)/32,d=8*t*Math.exp(-.5*t*t)
    p.x+=.74*d
    p.z-=.67*d
  })
  const smooth=path.map((_,i)=>{
    const width=id==='abudhabi'?sigma+9*Math.exp(-.5*((i-2620)/77)**2):id==='spa'?sigma+14*Math.exp(-.5*((i-365)/78)**2):sigma
    const q=new V()
    let sum=0
    for(let j=-Math.ceil(4*width);j<=4*width;j++){
      const w=Math.exp(-.5*(j/width)**2)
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
    const factors=new V(scale,spec.fixedHeight?1:scale,scale)
    line=line.map((_,i)=>m.get(i*m.length/n).multiply(factors))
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
  const tunnel=spec.pitUnderpass
  if(tunnel){
    // 同一米表驱动坡道路面和车身姿态。 Share the ramp profile between road and car.
    tunnel.depth=Array.from({length:tunnel.up+1},(_,s)=>{
      const u=Math.max(0,Math.min(1,(s-tunnel.down)/(tunnel.portal-tunnel.down),(tunnel.up-s)/(tunnel.up-tunnel.open)))
      return round(-tunnel.drop*u*u*(3-2*u))
    })
  }
  return {format:'AIF1/1',id,cn,pitUnderpass:spec.pitUnderpass,name:source.properties.Name,source:code,length,sectors,laps,turns,checkpoints,grid,
    axes:'m: +X east, +Y up, -Z north. Origin at timing line. Positive offset left.',
    estimates:'Approximate elevation, width, turns, grid and timing line. No banking.',
    columns:['s','x','y','z','tx','ty','tz','halfWidth','curvatureLeft'],samples}
}
const selected=process.argv.slice(2)
for(const spec of specs){
  if(selected.length&&!selected.includes(spec.id))continue
  const root=path=>new URL(path,import.meta.url)
  const src=JSON.parse(await readFile(root('source/'+spec.code+'.geojson'))).features[0]
  const track=build(src,spec)
  const model=makeModel(track)
  await writeFile(root(spec.id+'.json'),JSON.stringify(track))
  await writeFile(root(spec.id+'.glb'),model)
  console.log(track.id,track.samples.length,'samples, min radius', (1/Math.max(...track.samples.map(row=>Math.abs(row[8])))).toFixed(1),'m, GLB',model.length)
}
