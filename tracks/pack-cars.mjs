import {readFile} from 'node:fs/promises'

// Optional private garage export. Only the named entrant gets the extra GLB.
// The model comes from the local packer, never from a replay or query string.
export async function packCars(add,args=process.argv.slice(4)){
  const i=args.indexOf('--livery')
  const driver=args[i+1],file=args[i+2]
  if(i!==-1){
    if(!driver?.trim()||!file)throw Error('Expected --livery DRIVER MODEL.glb')
    const bytes=await readFile(file)
    if(bytes.toString('ascii',0,4)!=='glTF'||bytes.readUInt32LE(8)!==bytes.length)throw Error('Invalid garage GLB')
    const doc=JSON.parse(bytes.toString('utf8',20,20+bytes.readUInt32LE(12)))
    const names=new Set(doc.nodes.map(n=>n.name))
    const parts=['BODY','STEER_BASE','WHEEL_LF','WHEEL_RF','WHEEL_LR','WHEEL_RR','WING_REAR_1','WING_REAR_2',
      'FRONTWINGMOVING_FL_1','FRONTWINGMOVING_FL_2','FRONTWINGMOVING_FR_1','FRONTWINGMOVING_FR_2']
    if(!parts.every(p=>names.has(p))||[...doc.buffers,...(doc.images??[])].some(x=>x.uri))
      throw Error('Use a self-contained Formula Meow garage export')
    add('featured-car',bytes)
  }
  const liveryDriver=i===-1?null:driver,special={}
  for(const number of ['08','09']){
    const pos=args.indexOf('--s01-'+number)
    if(pos<0)continue
    const owner=args[pos+1]
    if(!owner?.trim()||owner.startsWith('--')||owner===liveryDriver||Object.values(special).includes(owner))
      throw Error('Expected a distinct driver for --s01-'+number)
    special['s01-'+number]=owner
    add('s01-'+number,await readFile('assets/'+number+'/s01.glb'))
  }
  // 旧导出只取车衣，三款共用一份精模。 Keep only the wrap image from each legacy export.
  add('chassis',await readFile('assets/chassis-low.glb'))
  const artwork=[]
  for(const name of ['04-gemini','06-gpt','03-claude']){
    const bytes=await readFile('models/'+name+'.glb')
    const start=28+bytes.readUInt32LE(12)
    const doc=JSON.parse(bytes.toString('utf8',20,start-8))
    const meta=doc.nodes.find(o=>o.name==='AIF1')?.extras
    // Earlier garage exports recorded the numbered layout only in the credit.
    if(meta?.livery&&!(meta.numbered??meta.credits?.endsWith('AIF1 team colours and numbers.')))artwork.push(name)
    const paint=doc.materials.find(m=>m.name==='AIF1_Wrap')
    const texture=doc.textures[paint.pbrMetallicRoughness.baseColorTexture.index]
    const view=doc.bufferViews[doc.images[texture.source].bufferView]
    const offset=start+(view.byteOffset??0)
    add(name,bytes.subarray(offset,offset+view.byteLength))
  }
  return {liveryDriver,special,artwork}
}
