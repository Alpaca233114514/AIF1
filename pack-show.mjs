import { readFile, writeFile } from 'node:fs/promises'
import { teams, meow } from './liveries.js'
import { racingStripes } from './server.mjs'

const read=path=>readFile(path,'utf8')
const modules={
  './three.core.min.js':'node_modules/three/build/three.core.min.js',
  'three':'node_modules/three/build/three.module.min.js',
  '../utils/BufferGeometryUtils.js':'node_modules/three/examples/jsm/utils/BufferGeometryUtils.js',
  ...Object.fromEntries(['loaders/GLTFLoader','environments/RoomEnvironment','controls/OrbitControls',
    'exporters/GLTFExporter','libs/meshopt_decoder.module'].map(k=>['three/addons/'+k+'.js','node_modules/three/examples/jsm/'+k+'.js'])),
  ...Object.fromEntries(['legacy','liveries','paint','show-car','car','viewer'].map(k=>['./'+k+'.js',k+'.js']))
}

async function boot(){
  try{
    window.aif1Show=true
    const urls=new Map()
    // Resolve imports in dependency order. 按依赖顺序解析内嵌模块。
    for(const node of document.querySelectorAll('script[data-module]')){
      const code=node.textContent.replace(/\bfrom\s*(['"])([^'"\n]+)\1/g,
        (match,quote,path)=>urls.has(path)?'from "'+urls.get(path)+'"':match)
      urls.set(node.dataset.module,URL.createObjectURL(new Blob([code],{type:'text/javascript'})))
      if(node.dataset.module==='../utils/BufferGeometryUtils.js')
        urls.set('three/addons/utils/BufferGeometryUtils.js',urls.get(node.dataset.module))
      node.remove()
    }
    await import(urls.get('./viewer.js'))
  }catch(error){
    document.querySelector('#status').textContent='无法打开离线车库，请使用新版 Chrome 或 Edge。'
    console.error(error)
  }
}

const parts=[]
for(const [name,file] of Object.entries(modules)){
  const code=await read(file)
  if(/<\/script/i.test(code))throw Error('Cannot embed '+file)
  parts.push('<script type="text/plain" data-module="'+name+'">'+code+'</script>')
}
const missing=[]
for(const key of ['chassis',...Object.keys(teams)]){
  const model=key==='chassis'
  let bytes,mime=model?'model/gltf-binary':'image/png'
  try{
    bytes=await readFile('assets/'+key+(model?'.glb':'.png'))
  }catch(error){
    if(model||error.code!=='ENOENT')throw error
    missing.push(key)
    bytes=Buffer.from(racingStripes(teams[key]))
    mime='image/svg+xml'
  }
  parts.push('<script type="application/octet-stream" id="asset-'+key+'" data-mime="'+
    mime+'">'+bytes.toString('base64')+'</script>')
}
const credits=[meow,await read('docs/meow-LICENSE.txt'),...new Set(Object.values(teams).map(t=>t.credit)),
  'Three.js r180',await read('node_modules/three/LICENSE')].join('\n')
const html=(await read('index.html'))
  .replace('<link rel="stylesheet" href="garage.css">','<style>'+await read('garage.css')+'</style>')
  .replace(/<script type="importmap">.*?<\/script>/,'')
  .replace('<script type="module" src="viewer.js"></script>',()=>
    '<!--\n'+credits+'\n-->\n'+parts.join('\n')+'\n<script>('+boot.toString()+')()</script>')
const output=process.argv[2] || 'AIF1-Garage-25.html'
await writeFile(output,html,{flag:'wx'})
if(missing.length)console.warn('Using racing stripes for missing artwork:',missing.join(', '))
console.log(output,Buffer.byteLength(html),'bytes')
