import * as T from 'three'
import {MeshoptDecoder} from 'meshopt'
import {alignRaceWrap,separateWrapUV,racePaint,raceWrapMap,finishSill} from './paint.js'
import {legacy} from './legacy.js'
import {bindDetail} from './car-detail.js'
import {carIndex} from 'motion'

// The two S01 exports are independent GLBs. Reuse immutable buffers only when
// both files describe the same surface, even after the UHD shadow pass is added.
function identical(a,b){
  if(!a||!b||a.itemSize!==b.itemSize||a.normalized!==b.normalized||
     a.data?.stride!==b.data?.stride||a.offset!==b.offset)return false
  const x=a.array,y=b.array
  if(x.constructor!==y.constructor||x.length!==y.length)return false
  for(let i=0;i<x.length;i++)if(x[i]!==y[i])return false
  return true
}

function shareChassis(first,second){
  second.traverse(mesh=>{
    if(!mesh.isMesh||!mesh.name||mesh.isSkinnedMesh)return
    const a=first.getObjectByName(mesh.name)?.geometry,b=mesh.geometry
    if(!a||a.groups.length||b.groups.length||Object.keys(a.morphAttributes).length||
       Object.keys(b.morphAttributes).length||a.drawRange.start!==b.drawRange.start||
       a.drawRange.count!==b.drawRange.count||!identical(a.index,b.index))return
    const names=Object.keys(a.attributes)
    if(names.length===Object.keys(b.attributes).length&&names.every(k=>identical(a.attributes[k],b.attributes[k])))
      mesh.geometry=a
  })
}

export async function loadFleet(loader,unpack,atlas,owner,special,artwork=[],uhd,film,seatDriver){
  const skin=['04-gemini','06-gpt','03-claude']
  if(owner)skin.push('featured-car')
  const chassis=(await loader.setMeshoptDecoder(MeshoptDecoder).parseAsync(await unpack('chassis'),'')).scene
  // UVs differ only on the shell. The wheels, optics, floor and wings stay shared.
  const shell=chassis.getObjectByName('BODY_1')
  const art=artwork.length?shell.clone():null
  if(art){
    separateWrapUV(art)
    alignRaceWrap(art,false)
  }
  alignRaceWrap(shell,true)
  const fleet=await Promise.all([...skin,...Object.keys(special)].map(async (name,index)=>{
    const bytes=await unpack(name)
    const stock=index<3
    const car=stock?chassis.clone():(await loader.parseAsync(bytes,'')).scene
    if(stock){
      const illustrated=artwork.includes(name)
      if(illustrated)car.getObjectByName('BODY_1').geometry=art.geometry
      const bitmap=await createImageBitmap(new Blob([bytes]))
      try{
        const paint=racePaint(shell.material,raceWrapMap(legacy[name.slice(3)],bitmap,illustrated))
        car.traverse(o=>{if(o.material?.name==='AIF1_Wrap')o.material=paint})
      }finally{bitmap.close()}
    }
    seatDriver?.(car)
    car.traverse(o=>{if(o.isMesh){o.castShadow=o.receiveShadow=true;atlas.receive(o.material)}if(o.material?.map)o.material.map.anisotropy=4})
    if(stock)finishSill(car.getObjectByName('BODY_1').material)
    if(uhd){uhd.car(car,stock);film?.paint(car,atlas,stock);return car}
    const contact=new T.Mesh(new T.CircleGeometry(1,32),new T.MeshBasicMaterial({color:0,transparent:true,opacity:.38,depthWrite:false}))
    contact.name='GroundShadow'
    contact.scale.set(1.04,2.63,1);contact.rotation.x=-Math.PI/2;contact.position.y=.012
    car.add(contact)
    return car
  }))
  const drivers=Object.values(special)
  if(drivers.length===2)shareChassis(fleet[skin.length],fleet[skin.length+1])
  return (name,seat)=>{
    const id=drivers.indexOf(name)
    const index=id<0?carIndex(name,seat,owner):skin.length+id
    const car=fleet[index].clone()
    if(index<3||id>=0||car.getObjectByName('AIF1')?.userData.chassis==='chassis-low')bindDetail(car)
    return car
  }
}
