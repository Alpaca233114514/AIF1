import {readFile,open,readdir} from 'node:fs/promises'
import {gzipSync,gunzipSync} from 'node:zlib'
import {execFileSync} from 'node:child_process'
import {packCars} from '../tracks/pack-cars.mjs'
import {existsSync} from 'node:fs'
import {makeModel} from './model.mjs'

const read=p=>readFile(p,'utf8')
const fuhd=process.argv.includes('--fuhd'),uhd=fuhd||process.argv.includes('--uhd')
const base=process.argv[2]||'tmp/gp-demo-final/short'
const dest=process.argv[3]||'circuit-hd/AIF1-Circuits.html'
const showcase=process.argv.includes('--showcase')
if(showcase&&(!uhd||fuhd||process.argv.includes('--livery')))throw Error('Use --showcase with --uhd and no --livery')
const replays={},inputs=Object.create(null)
const unpackRace=async file=>JSON.parse(gunzipSync(await readFile(file)))
let modern=false
for(const file of (await readdir(base+'/回放')).sort()){
  if(!file.endsWith('.json.gz'))continue
  const source=base+'/回放/'+file
  const replay=await unpackRace(source)
  if(showcase&&(!replay.spectator_only||replay.names?.length!==22||inputs[replay.header.track]))
    throw Error('Expected one showcase22 replay per track')
  inputs[replay.header.track]??=source
  if(replay.header.track==='shanghai')modern=replay.frames[0].cars[0].travel!==undefined
}
const single=process.argv.includes('--single')
if(!single&&!showcase&&!inputs.baku){
  const demo=modern?base+'/baku-dynamics.json.gz':'circuit-hd/baku/baku.json.gz'
  if(!existsSync(demo))execFileSync('python',['-B','-X','utf8','circuit-hd/baku/demo.py',...(modern?[demo]:[])],{stdio:'inherit'})
  inputs.baku=demo
}
const modules={
  './three.core.min.js':'build/three.core.min.js',
  'three':'build/three.module.min.js',
  '../utils/BufferGeometryUtils.js':'examples/jsm/utils/BufferGeometryUtils.js',
  'meshopt':'examples/jsm/libs/meshopt_decoder.module.js',
  'meshoptimizer':'./node_modules/meshoptimizer/meshopt_simplifier.module.js',
  './paint.js':'./paint.js',
  './legacy.js':'./legacy.js',
  './car-detail.js':'./tracks/car-detail.js',
  './tyre-wear.js':'./tracks/tyre-wear.js',
  'loader':'examples/jsm/loaders/GLTFLoader.js',
  'orbit':'examples/jsm/controls/OrbitControls.js',
  'room':'examples/jsm/environments/RoomEnvironment.js',
  'shadows':'./tracks/shadows.js',
  './instruments.js':'./tracks/instruments.js',
  'hud':'./tracks/hud.js',
  'camera':'./tracks/camera.js',
  'motion':'./tracks/motion.js',
  './fleet.js':'./tracks/fleet.js',
  'mediabunny':'./node_modules/mediabunny/dist/bundles/mediabunny.min.mjs',
  'director':'./tracks/director.js',
  'detail':'./circuit-hd/detail.js',
  './stream.js':'./circuit-hd/stream.js',
  './temporal.js':'./circuit-hd/temporal.js',
  './fuhd.js':'./circuit-hd/fuhd.js',
  'driver':'./tracks/arena-driver.mjs',
  './showcase.js':'./circuit-hd/showcase.js',
  'main':'./circuit-hd/viewer.js'
}
const sources={}
for(const [key,path] of Object.entries(modules)){
  const code=await read(path.startsWith('./')?path:'node_modules/three/'+path)
  sources[key]=key==='driver'?code.replace('three/addons/utils/','../utils/'):code
}
const blocks=[],buttons=[]
function add(id,bytes){
  const data=gzipSync(bytes,{level:7}).toString('base64')
  blocks.push('<script type="application/octet-stream" id="pkg-'+id+'">'+data+'</script>')
}
const catalog=Object.keys(JSON.parse(await read('tracks/circuits.json')))
const extra=catalog.slice(4)
const ids=single?Object.keys(inputs):showcase?[...catalog,"baku"].filter(id=>inputs[id]):[...catalog.slice(0,4),'baku',...extra.filter(id=>inputs[id])]
if(single&&ids.length!==1)throw Error('Expected one circuit for --single')
// 每站独立压缩，避免九站回放合成超大 JSON。 Bound memory and string length by packing one race at a time.
if(showcase&&(!ids.length||ids.length!==Object.keys(inputs).length))throw Error('Missing or unsupported showcase track')
for(const id of ids){
  if(!inputs[id])throw Error('Missing replay for '+id)
  const race=await unpackRace(inputs[id])
  if(showcase)race.showcase=true
  const data=await readFile((id==='baku'?'circuit-hd/baku/':'tracks/')+id+'.json')
  const track=JSON.parse(data)
  if(JSON.stringify(race.header.checkpoints)!==JSON.stringify(track.checkpoints))
    throw Error('Checkpoint layout differs from replay for '+id)
  race.guide=JSON.parse(execFileSync('python',['-X','utf8','tracks/guide.py',id]))
  const model=makeModel(track,race.header.pit_lane,true,uhd,undefined,fuhd)
  add(id+'.json',data)
  add(id,model)
  add('race-'+id,Buffer.from(JSON.stringify(race)))
  replays[id]=null
  buttons.push('<button data-track="'+id+'">'+track.cn+'</button>')
  console.log(id,model.length)
}
const cars=await packCars(add)
add('data',Buffer.from(JSON.stringify({sources,replays,...cars,showcase})))
async function boot(){
  try{
    window.unpack=async id=>{
      const encoded=document.getElementById('pkg-'+id).textContent
      let a
      if(Uint8Array.fromBase64)a=Uint8Array.fromBase64(encoded)
      else{
        const raw=atob(encoded)
        a=new Uint8Array(raw.length)
        for(let i=0;i<a.length;i++)a[i]=raw.charCodeAt(i)
      }
      const stream=new Blob([a]).stream().pipeThrough(new DecompressionStream('gzip'))
      return new Response(stream).arrayBuffer()
    }
    const {sources,replays,liveryDriver,special,artwork,showcase}=JSON.parse(new TextDecoder().decode(await unpack('data')))
    window.liveryDriver=liveryDriver;window.special=special;window.showcase22=showcase
    window.stockArt=showcase?[]:artwork
    window.replays=replays
    const urls=new Map()
    for(const [key,src] of Object.entries(sources)){
      const code=src.replace(/\bfrom\s*(['"])([^'"\n]+)\1/g,(all,q,name)=>urls.has(name)?'from "'+urls.get(name)+'"':all)
      urls.set(key,URL.createObjectURL(new Blob([code],{type:'text/javascript'})))
    }
    await import(urls.get('main'))
  }catch(err){
    document.getElementById('status').textContent='加载失败，请使用支持 WebGL 2 的新版 Chrome 或 Edge。'
    console.error(err)
  }
}
const credits=['Layout data: https://github.com/bacinger/f1-circuits',await read('tracks/source/LICENSE.md'),
  'Meshoptimizer',await read('node_modules/meshoptimizer/LICENSE.md'),
  'Mediabunny 1.66.7, MPL-2.0, source: https://github.com/Vanilagy/mediabunny/tree/v1.66.7',await read('node_modules/mediabunny/LICENSE'),
  'Three.js',await read('node_modules/three/LICENSE'),'Local race runner: https://github.com/chen-006/meow-ai-arena',await read('tracks/arena/LICENSE'),
  'F1 2026 concept by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel by DeX https://skfb.ly/pKNCK, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/',
  'Adapted by LibreCorsa https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md. Formula Meow added UVs, tyre markings and liveries. Character designs by ZipZipPipe https://space.bilibili.com/4168597 via 蓝色大肥鱼.com. All character rights reserved.'].join('\n')
let template=await read('circuit-hd/template.html')
template=template.replace('<!--TRACKS-->',buttons.join('')).replace('九站',ids.length+' 站')
if(uhd){
  const level=fuhd?'fuhd':'uhd'
  template=template.replace('赛道 HD','赛道 '+level.toUpperCase()).replace('<body>','<body data-quality="'+level+'">')
}
const [head,tail]=template
  .replace('/*HUD*/',await read('tracks/hud.css'))
  .replace('<!--HUD-->',await read('tracks/hud.html'))
  .split('<!--PACK-->')
const output=await open(dest,'wx')
try{
  await output.writeFile(head+'<!--\n'+credits+'\n-->\n')
  for(const block of blocks)await output.writeFile(block+'\n')
  await output.writeFile('<script>('+boot.toString()+')()</script>'+tail)
  console.log(dest,(await output.stat()).size,'bytes')
}finally{await output.close()}
