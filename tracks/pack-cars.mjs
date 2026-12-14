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
  for(const name of ['04-gemini','06-gpt','03-claude'])add(name,await readFile('models/'+name+'.glb'))
  return i===-1?null:driver
}
