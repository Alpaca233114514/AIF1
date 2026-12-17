// npm run pack:garage -- [output.html]
import {readFile,writeFile} from 'node:fs/promises'
import {basename} from 'node:path'
import {gzipSync} from 'node:zlib'
import {build} from 'esbuild-wasm'

const output=process.argv[2]||'AIF1-Garage-RT.html'
if(!/\.html$/i.test(output))throw Error('Expected an .html output file')
const text=path=>readFile(path,'utf8')
async function bundle(){
  const result=await build({
    entryPoints:['garage/garage.js','garage/worker.js'],outdir:'dist',
    bundle:true,write:false,platform:'browser',target:'es2022',
    format:'iife',minify:true,legalComments:'inline'
  })
  return Object.fromEntries(result.outputFiles.map(file=>[basename(file.path,'.js'),file.contents]))
}
function block(id,bytes){
  const data=gzipSync(bytes,{level:6}).toString('base64')
  return '<script type="application/octet-stream" id="'+id+'">'+data+'</script>'
}
async function boot(){
  try{
    const node=document.getElementById('app')
    const bytes=Uint8Array.from(atob(node.textContent),c=>c.charCodeAt(0))
    node.remove()
    const reader=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))
    const script=document.createElement('script')
    script.textContent=await new Response(reader).text()
    document.body.append(script)
  }catch(error){
    document.getElementById('status').textContent='请用支持 WebGL 2 和解压缩的新版 Chrome 或 Edge 打开车库。'
    console.error(error)
  }
}
const credits=await Promise.all(['three','three-mesh-bvh','three-gpu-pathtracer'].map(async name=>
  name+'\n'+await text('node_modules/'+name+'/LICENSE')))
// The decoder bundled in three/addons/libs uses the same MIT terms.
const decoder=await text('node_modules/three/examples/jsm/libs/meshopt_decoder.module.js')
const copyright=decoder.match(/^\/\/ (Copyright [^\r\n]+)/m)?.[1]
if(!copyright)throw Error('Missing MeshoptDecoder copyright')
credits[0]=credits[0].replace('Permission is hereby granted',()=> 'MeshoptDecoder\n'+copyright+'\n\nPermission is hereby granted')
const [html,css,{garage,worker},model]=await Promise.all([
  text('garage/garage.html'),text('garage/garage.css'),bundle(),readFile('assets/chassis-low.glb')
])
const parts=[
  '<!--\n'+credits.join('\n')+'\n-->',
  block('model',model),
  block('worker',worker),block('app',garage),
  '<script>('+boot.toString()+')()</script>'
]
const page=html.replace('<link rel="stylesheet" href="garage.css">',()=>'<style>'+css+'</style>')
  .replace('<!-- bundle -->',()=>parts.join('\n'))
await writeFile(output,page,{flag:'wx'})
console.log(output,Buffer.byteLength(page),'bytes')
