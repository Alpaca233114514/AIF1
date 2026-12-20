import {readFile,writeFile,readdir} from 'node:fs/promises'
import {gzipSync,gunzipSync} from 'node:zlib'
import {makeModel} from './model.mjs'
import {execFileSync} from 'node:child_process'
import {packCars} from './pack-cars.mjs'

const read=p=>readFile(p,'utf8')
const base=process.argv[2]
const dest=process.argv[3]||'AIF1-Tracks.html'
const ids=['shanghai','monaco','barcelona','miami']
const replays={}
for(const file of (await readdir(base+'/回放')).sort()){
  if(!file.endsWith('.json.gz'))continue
  const replay=JSON.parse(gunzipSync(await readFile(base+'/回放/'+file)))
  if(ids.includes(replay.header.track))replays[replay.header.track]??=replay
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
  'main':'./tracks/viewer.js'
}
const sources={}
for(const [key,path] of Object.entries(modules))sources[key]=await read(path.startsWith('./')?path:'node_modules/three/'+path)
const files={}
for(const id of ids){
  if(!replays[id])throw Error('Missing replay for '+id)
  replays[id].guide=JSON.parse(execFileSync('python',['-X','utf8','tracks/guide.py',id]))
  files[id+'.json']=await readFile('tracks/'+id+'.json')
  const pit=replays[id].header.pit_lane
  files[id]=makeModel(JSON.parse(files[id+'.json']),pit)
  if(JSON.stringify(replays[id].header.checkpoints)!==JSON.stringify(JSON.parse(files[id+'.json']).checkpoints))
    throw Error('Checkpoint layout differs from replay for '+id)
}
const cars=await packCars((key,bytes)=>{files[key]=bytes})
files.data=Buffer.from(JSON.stringify({sources,replays,...cars}))
const blocks=Object.entries(files).map(([id,bytes])=>'<script type="application/octet-stream" id="pkg-'+id+'">'+gzipSync(bytes,{level:7}).toString('base64')+'</script>').join('\n')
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
    const {sources,replays,liveryDriver,special,artwork}=JSON.parse(new TextDecoder().decode(await unpack('data')))
    window.liveryDriver=liveryDriver;window.special=special;window.stockArt=artwork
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
const html=(await read('tracks/template.html'))
  .replace('/*HUD*/',await read('tracks/hud.css'))
  .replace('<!--HUD-->',await read('tracks/hud.html'))
  .replace('<!--PACK-->',()=>'<!--\n'+credits+'\n-->\n'+blocks+'\n<script>('+boot.toString()+')()</script>')
await writeFile(dest,html,{flag:'wx'})
console.log(dest,Buffer.byteLength(html),'bytes')
