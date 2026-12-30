import {readFile,writeFile} from 'node:fs/promises'
import {basename} from 'node:path'
import {fileURLToPath} from 'node:url'
import {gzipSync} from 'node:zlib'
import {build} from 'esbuild-wasm'
import {teams,meow,personal} from '../liveries.js'
import {credit as autumnCredit} from '../itasha/autumn.js'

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
    if(document.body.hasAttribute('data-arena'))window.addEventListener('message',event=>{
      if(event.source!==window.parent||event.data!=='aif1-garage'||!event.ports[0])return
      window.entryPort=event.ports[0]
      window.entryPort.onmessage=({data})=>window.dispatchEvent(new CustomEvent('aif1-entry',{detail:data}))
    })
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

// 仅供缩略图和原画查看。 Preview only, never applied to the LC26 mesh.
async function modelPanels(){
  const panels={}
  for(const [key,t] of Object.entries(personal)){
    if(!t.model)continue
    const glb=await readFile(t.model)
    if(glb.toString('ascii',0,4)!=='glTF'||glb.readUInt32LE(4)!==2||glb.readUInt32LE(8)!==glb.length)
      throw Error('Invalid or truncated GLB: '+key)
    const end=20+glb.readUInt32LE(12)
    const doc=JSON.parse(glb.toString('utf8',20,end))
    const paint=doc.materials.find(m=>m.name==='AIF1_Wrap')
    const texture=doc.textures[paint.pbrMetallicRoughness.baseColorTexture.index]
    const image=doc.images[texture.source]
    const view=doc.bufferViews[image.bufferView]
    const start=end+8+(view.byteOffset||0)
    const png=glb.subarray(start,start+view.byteLength)
    // GLB may pad the PNG to a four-byte boundary. 末尾允许 0–3 字节对齐填充。
    const trailer=png.subarray(-11).indexOf(Buffer.from('49454e44ae426082','hex'))
    const size=t.layout==='s01'?4096:3072
    if(image.mimeType!=='image/png'||png.length!==view.byteLength||png.toString('hex',0,8)!=='89504e470d0a1a0a'||
       png.readUInt32BE(16)!==size||png.readUInt32BE(20)!==size||trailer<0)
      throw Error('Unexpected model atlas: '+key)
    panels[key]=png.toString('base64')
  }
  return panels
}

export async function communityPanels(){
  const panels=await modelPanels()
  const files=Object.fromEntries(Object.entries(panels).map(([key,data])=>[key+'.png',data]))
  for(const key of ['adachi','bokuyaba','bloom-into-you','botan','irreel','saki','404']){
    files[key+'.webp']=(await readFile('assets/community/'+key+'.webp')).toString('base64')
  }
  return files
}

async function optionalArt(key){
  for(const path of ['assets/'+key+'.png','tmp/meow-wraps/'+key+'.webp']){
    try{return await readFile(path)}
    catch(error){if(error.code!=='ENOENT')throw error}
  }
}

// 打包时复用实车画布，整车只采样一张贴图。 Bake the same atlas the live garage paints.
async function bake(keys,pictures){
  const {chromium}=await import('playwright-core')
  const bundle=await build({entryPoints:['paint.js'],bundle:true,write:false,format:'iife',globalName:'paint'})
  const browser=await chromium.launch({channel:process.env.AIF1_BROWSER||'chrome',headless:true,chromiumSandbox:true})
  try{
    const page=await browser.newPage({offline:true})
    await page.addScriptTag({content:bundle.outputFiles[0].text})
    const wraps=[]
    for(const [i,key] of keys.entries()){
      if(!pictures[i])continue
      const data=await page.evaluate(async ([team,source])=>{
        const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(source):Uint8Array.from(atob(source),c=>c.charCodeAt(0))
        const bitmap=await createImageBitmap(new Blob([bytes]))
        try{
          const map=paint.paintAtlas(team,bitmap)
          return map.image.toDataURL('image/webp',.98)
        }finally{bitmap.close()}
      },[teams[key],pictures[i].toString('base64')])
      if(!data.startsWith('data:image/webp;base64,'))throw Error('Failed to bake '+key)
      wraps.push(block('wrap-'+key,Buffer.from(data.split(',')[1],'base64')))
    }
    console.log('Baked',wraps.length,'/',keys.length,'illustrated wraps')
    return wraps
  }finally{await browser.close()}
}

// One document for the local server and the offline file. The autumn preset
// only embeds its own optional image, even in a checkout full of private art.
export async function buildGarage({autumn=false,cover,race=false,baked=false,arena=false}={}){
  const credits=await Promise.all(['three','three-mesh-bvh','three-gpu-pathtracer'].map(async name=>
    name+'\n'+await text('node_modules/'+name+'/LICENSE')))
  const decoder=await text('node_modules/three/examples/jsm/libs/meshopt_decoder.module.js')
  const copyright=decoder.match(/^\/\/ (Copyright [^\r\n]+)/m)?.[1]
  if(!copyright)throw Error('Missing MeshoptDecoder copyright')
  credits[0]=credits[0].replace('Permission is hereby granted',()=> 'MeshoptDecoder\n'+copyright+'\n\nPermission is hereby granted')
  const [html,css,{garage,worker},model]=await Promise.all([
    text('garage/garage.html'),text('garage/garage.css'),bundle(),readFile('assets/chassis-low.glb')
  ])
  const keys=arena||autumn?[]:Object.keys(teams)
  const pictures=await Promise.all(keys.map(optionalArt))
  const art=pictures.flatMap((data,i)=>data?[block('art-'+keys[i],data)]:[])
  if(!autumn){
    const missing=keys.filter((key,i)=>!pictures[i])
    if(missing.length)console.warn('Numbered only (no PNG or WebP):',missing.join(', '))
    if(baked&&art.length)art.push(...await bake(keys,pictures))
  }
  if(!arena&&!autumn){
    for(const [key,t] of Object.entries(personal)){
      if(t.model)art.push(block(key+'.glb',await readFile(t.model)))
    }
    for(const [file,data] of Object.entries(await communityPanels()))art.push(block('art-'+file.split('.')[0],Buffer.from(data,'base64')))
  }
  if(!autumn&&(art.length||arena)){
    const artists=keys.filter((key,i)=>pictures[i]).map(key=>teams[key].credit)
    credits.push(meow,await text('docs/meow-LICENSE.txt'),...new Set(artists.filter(name=>name!==meow)))
  }
  credits.push('00 · '+personal.adachi.credit+' · '+autumnCredit)
  if(autumn&&!cover)art.push(block('art-adachi',await readFile('assets/community/adachi.webp')))
  if(cover){
    const bytes=await readFile(cover)
    if(bytes.toString('hex',0,8)!=='89504e470d0a1a0a'&&bytes.toString('hex',0,3)!=='ffd8ff')
      throw Error('Expected a PNG or JPEG cover')
    art.push(block('art-cover',bytes))
  }
  const parts=[
    '<!--\n'+credits.join('\n')+'\n-->',
    ...(arena?['<!-- arena-panels -->']:[]),
    block('model',model),...art,block('worker',worker),block('app',garage),
    '<script>('+boot.toString()+')()</script>'
  ]
  return html.replace('<body ',()=>'<body '+(arena?'data-arena ':'')+(autumn?'data-autumn ':'')+(race?'data-race ':''))
    .replace('<link rel="stylesheet" href="garage.css">',()=>'<style>'+css+'</style>')
    .replace('<!-- bundle -->',()=>parts.join('\n'))
}

export async function pack(args){
  const [output='AIF1-Garage.html',...options]=args
  if(!/\.html$/i.test(output))throw Error('Expected an .html output file')
  const race=options.includes('--race')
  const [preset,cover,extra]=options.filter(arg=>arg!=='--race')
  if((preset&&preset!=='--autumn')||extra||(race&&!preset))throw Error('Expected [output.html] [--autumn [cover.png|cover.jpg] [--race]]')
  const page=await buildGarage({baked:true,autumn:preset==='--autumn',cover,race})
  await writeFile(output,page,{flag:'wx'})
  console.log(output,Buffer.byteLength(page),'bytes')
}
if(process.argv[1]===fileURLToPath(import.meta.url))await pack(process.argv.slice(2))
