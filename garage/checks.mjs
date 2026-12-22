import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

export async function selectCar(page,key){
  await page.click(key==='bare'?'#bare':'#strip [data-team="'+key+'"]')
  await page.waitForSelector('body[data-team="'+key+'"] #download:enabled')
}

export async function download(page,button,expected){
  const [file]=await Promise.all([page.waitForEvent('download'),page.click(button)])
  try{
    if(expected)assert.equal(file.suggestedFilename(),expected)
    return await readFile(await file.path())
  }finally{await file.delete()}
}

export function checkModel(data,key,checkWrap){
  assert.equal(data.toString('ascii',0,4),'glTF')
  assert.equal(data.readUInt32LE(8),data.length)
  const gltf=JSON.parse(data.toString('utf8',20,20+data.readUInt32LE(12)))
  const meta=gltf.nodes.find(n=>n.name==='AIF1').extras
  assert.equal(meta.livery,key)
  assert.equal(typeof meta.numbered,'boolean')
  assert.equal(gltf.nodes.filter(n=>/^WHEEL_..$/.test(n.name)).length,4)
  const paint=gltf.materials.find(m=>m.name==='AIF1_Wrap')
  const texture=gltf.textures[paint.pbrMetallicRoughness.baseColorTexture.index]
  const image=gltf.images[texture.source]
  const view=gltf.bufferViews[image.bufferView]
  assert.ok(view.byteLength>100000,key)
  const offset=28+data.readUInt32LE(12)+(view.byteOffset??0)
  checkWrap?.(data.subarray(offset,offset+view.byteLength))
  assert.ok([...gltf.buffers,...gltf.images].every(resource=>!resource.uri))
  let triangles=0
  for(const mesh of gltf.meshes)for(const p of mesh.primitives){
    if(p.material===gltf.materials.indexOf(paint))assert.ok(p.attributes.TEXCOORD_0!=null)
    triangles+=gltf.accessors[p.indices].count/3
  }
  assert.equal(triangles,536563)
  return meta
}
