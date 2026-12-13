import {readFile,writeFile,readdir} from 'node:fs/promises'
import {gzipSync,gunzipSync} from 'node:zlib'
import {execFileSync} from 'node:child_process'
import {existsSync} from 'node:fs'
import {makeModel} from './model.mjs'

const read=p=>readFile(p,'utf8')
const uhd=process.argv.includes('--uhd')
const base=process.argv[2]||'tmp/gp-demo-final/short'
const dest=process.argv[3]||'circuit-hd/AIF1-Circuits.html'
const replays={}
for(const file of (await readdir(base+'/回放')).sort()){
  if(!file.endsWith('.json.gz'))continue
  const replay=JSON.parse(gunzipSync(await readFile(base+'/回放/'+file)))
  replays[replay.header.track]??=replay
}
if(!replays.baku){
  const modern=replays.shanghai?.frames[0].cars[0].travel!==undefined
  const demo=modern?base+'/baku-dynamics.json.gz':'circuit-hd/baku/baku.json.gz'
  if(!existsSync(demo))execFileSync('python',['-B','-X','utf8','circuit-hd/baku/demo.py',...(modern?[demo]:[])],{stdio:'inherit'})
  replays.baku=JSON.parse(gunzipSync(await readFile(demo)))
}
const modules={
  './three.core.min.js':'build/three.core.min.js',
  'three':'build/three.module.min.js',
  '../utils/BufferGeometryUtils.js':'examples/jsm/utils/BufferGeometryUtils.js',
  'loader':'examples/jsm/loaders/GLTFLoader.js',
  'orbit':'examples/jsm/controls/OrbitControls.js',
  'room':'examples/jsm/environments/RoomEnvironment.js',
  'shadows':'./tracks/shadows.js',
  'hud':'./tracks/hud.js',
  'camera':'./tracks/camera.js',
  'motion':'./tracks/motion.js',
  'detail':'./circuit-hd/detail.js',
  'main':'./circuit-hd/viewer.js'
}
const sources={}
for(const [key,path] of Object.entries(modules))sources[key]=await read(path.startsWith('./')?path:'node_modules/three/'+path)
const files={}
for(const id of ['shanghai','monaco','barcelona','miami','baku']){
  if(!replays[id])throw Error('Missing replay for '+id)
  replays[id].guide=JSON.parse(execFileSync('python',['-X','utf8','tracks/guide.py',id]))
  files[id+'.json']=await readFile((id==='baku'?'circuit-hd/baku/':'tracks/')+id+'.json')
  const pit=replays[id].header.pit_lane
  files[id]=makeModel(JSON.parse(files[id+'.json']),pit,true,uhd)
  console.log(id,files[id].length)
  if(JSON.stringify(replays[id].header.checkpoints)!==JSON.stringify(JSON.parse(files[id+'.json']).checkpoints))
    throw Error('Checkpoint layout differs from replay for '+id)
}
for(const name of ['04-gemini','06-gpt','03-claude'])files[name]=await readFile('models/'+name+'.glb')
if(uhd){
  // 回放按站解压，首屏只解析巴库。 Decode only the current race on first load.
  for(const id of Object.keys(replays)){
    files['race-'+id]=Buffer.from(JSON.stringify(replays[id]))
    replays[id]=null
  }
}
files.data=Buffer.from(JSON.stringify({sources,replays}))
const blocks=Object.entries(files).map(([id,bytes])=>'<script type="application/octet-stream" id="pkg-'+id+'">'+gzipSync(bytes,{level:7}).toString('base64')+'</script>').join('\n')
async function boot(){
  try{
    window.unpack=async id=>{
      const raw=atob(document.getElementById('pkg-'+id).textContent)
      const a=new Uint8Array(raw.length)
      for(let i=0;i<a.length;i++)a[i]=raw.charCodeAt(i)
      const stream=new Blob([a]).stream().pipeThrough(new DecompressionStream('gzip'))
      return new Response(stream).arrayBuffer()
    }
    const {sources,replays}=JSON.parse(new TextDecoder().decode(await unpack('data')))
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
  'Three.js',await read('node_modules/three/LICENSE'),'Local race runner: https://github.com/chen-006/meow-ai-arena',await read('tracks/arena/LICENSE'),
  'F1 2026 concept by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel by DeX https://skfb.ly/pKNCK, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/',
  'Adapted by LibreCorsa https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md. AIF1 added UVs, tyre markings and liveries. Character designs by ZipZipPipe https://space.bilibili.com/4168597 via 蓝色大肥鱼.com. All character rights reserved.'].join('\n')
let template=await read('circuit-hd/template.html')
if(uhd)template=template.replace('赛道 HD','赛道 UHD').replace('<body>','<body data-quality="uhd">')
const html=template
  .replace('/*HUD*/',await read('tracks/hud.css'))
  .replace('<!--HUD-->',await read('tracks/hud.html'))
  .replace('<!--PACK-->',()=>'<!--\n'+credits+'\n-->\n'+blocks+'\n<script>('+boot.toString()+')()</script>')
await writeFile(dest,html,{flag:'wx'})
console.log(dest,Buffer.byteLength(html),'bytes')
