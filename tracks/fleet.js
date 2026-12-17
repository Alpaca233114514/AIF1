import * as T from 'three'
import {MeshoptDecoder} from 'meshopt'
import {unwrap} from './paint.js'
import {bindDetail} from './car-detail.js'
import {carIndex} from 'motion'

export async function loadFleet(loader,unpack,atlas,owner,special,uhd,film,seatDriver){
  const skin=['04-gemini','06-gpt','03-claude']
  if(owner)skin.push('featured-car')
  const chassis=(await loader.setMeshoptDecoder(MeshoptDecoder).parseAsync(await unpack('chassis'),'')).scene
  chassis.updateMatrixWorld(true)
  chassis.traverse(o=>{if(o.material?.name==='AIF1_Wrap')unwrap(o)})
  const fleet=await Promise.all([...skin,...Object.keys(special)].map(async (name,index)=>{
    const bytes=await unpack(name)
    const car=index<3?chassis.clone():(await loader.parseAsync(bytes,'')).scene
    if(index<3){
      const map=new T.Texture(await createImageBitmap(new Blob([bytes])))
      map.flipY=false
      map.colorSpace=T.SRGBColorSpace
      map.needsUpdate=true
      const paint=new T.MeshStandardMaterial({name:'AIF1_Wrap',map,metalness:.18,roughness:.32,side:T.DoubleSide})
      car.traverse(o=>{if(o.material?.name==='AIF1_Wrap')o.material=paint})
    }
    seatDriver?.(car)
    car.traverse(o=>{if(o.isMesh){o.castShadow=o.receiveShadow=true;atlas.receive(o.material)}if(o.material?.map)o.material.map.anisotropy=4})
    if(uhd){uhd.car(car);film?.paint(car,atlas);return car}
    const contact=new T.Mesh(new T.CircleGeometry(1,32),new T.MeshBasicMaterial({color:0,transparent:true,opacity:.38,depthWrite:false}))
    contact.name='GroundShadow'
    contact.scale.set(1.04,2.63,1);contact.rotation.x=-Math.PI/2;contact.position.y=.012
    car.add(contact)
    return car
  }))
  const drivers=Object.values(special)
  return (name,seat)=>{
    const id=drivers.indexOf(name)
    const index=id<0?carIndex(name,seat,owner):skin.length+id
    const car=fleet[index].clone()
    if(index<3||id>=0)bindDetail(car)
    return car
  }
}
