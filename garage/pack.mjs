import {readFile,writeFile} from 'node:fs/promises'
import {basename} from 'node:path'
import {fileURLToPath} from 'node:url'
import {gzipSync} from 'node:zlib'
import {build} from 'esbuild-wasm'
import {teams,meow} from '../liveries.js'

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

async function optionalArt(key){
  try{return block('art-'+key,await readFile('assets/'+key+'.png'))}
  catch(error){if(error.code!=='ENOENT')throw error}
}

// One document for the local server and the offline file. The autumn preset
// only embeds its own optional image, even in a checkout full of private art.
export async function buildGarage({autumn=false,cover,race=false}={}){
  const credits=await Promise.all(['three','three-mesh-bvh','three-gpu-pathtracer'].map(async name=>
    name+'\n'+await text('node_modules/'+name+'/LICENSE')))
  const decoder=await text('node_modules/three/examples/jsm/libs/meshopt_decoder.module.js')
  const copyright=decoder.match(/^\/\/ (Copyright [^\r\n]+)/m)?.[1]
  if(!copyright)throw Error('Missing MeshoptDecoder copyright')
  credits[0]=credits[0].replace('Permission is hereby granted',()=> 'MeshoptDecoder\n'+copyright+'\n\nPermission is hereby granted')
  const [html,css,{garage,worker},model]=await Promise.all([
    text('garage/garage.html'),text('garage/garage.css'),bundle(),readFile('assets/chassis-low.glb')
  ])
  const keys=autumn?(cover?[]:['quartermaster-race']):Object.keys(teams)
  const pictures=await Promise.all(keys.map(optionalArt))
  const art=pictures.filter(Boolean)
  if(art.length){
    const artists=keys.filter((key,i)=>pictures[i]).map(key=>teams[key].credit)
    credits.push(meow,await text('docs/meow-LICENSE.txt'),...new Set(artists.filter(name=>name!==meow)))
  }
  if(cover){
    const bytes=await readFile(cover)
    if(bytes.toString('hex',0,8)!=='89504e470d0a1a0a')throw Error('Expected a PNG cover')
    art.push(block('art-cover',bytes))
  }
  const parts=[
    '<!--\n'+credits.join('\n')+'\n-->',
    block('model',model),...art,block('worker',worker),block('app',garage),
    '<script>('+boot.toString()+')()</script>'
  ]
  return html.replace('<body ',()=>'<body '+(autumn?'data-autumn ':'')+(race?'data-race ':''))
    .replace('<link rel="stylesheet" href="garage.css">',()=>'<style>'+css+'</style>')
    .replace('<!-- bundle -->',()=>parts.join('\n'))
}

export async function pack(args){
  const [output='AIF1-Garage.html',...options]=args
  if(!/\.html$/i.test(output))throw Error('Expected an .html output file')
  const race=options.includes('--race')
  const [preset,cover,extra]=options.filter(arg=>arg!=='--race')
  if((preset&&preset!=='--autumn')||extra||(race&&!preset))throw Error('Expected [output.html] [--autumn [cover.png] [--race]]')
  const page=await buildGarage({autumn:preset==='--autumn',cover,race})
  await writeFile(output,page,{flag:'wx'})
  console.log(output,Buffer.byteLength(page),'bytes')
}
if(process.argv[1]===fileURLToPath(import.meta.url))await pack(process.argv.slice(2))
