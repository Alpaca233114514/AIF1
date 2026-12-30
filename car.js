import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import {GLTFExporter} from 'three/addons/exporters/GLTFExporter.js'
import {paintAtlas,wrapTexture,racePaint,separateWrapUV,alignRaceWrap,unwrapRaceCar} from './paint.js'
import {autumn,drawWrap,edition,panelRect} from './itasha/autumn.js'
import {fantasque,drawFantasque} from './itasha/fantasque.js'
import {teams,personal} from './liveries.js'

export {teams}
export const autumnTeam={...personal.adachi,name:'安達としまむら',label:'ADACHI'}

async function localArt(key){
  const reply=await fetch('./assets/'+key+'.png')
  if(reply.status===404||reply.headers.get('Content-Type')?.startsWith('image/svg'))return null
  if(!reply.ok)throw Error('Cannot load artwork')
  return reply.blob()
}

// The studio owns the lighting. Only the car, its current UVs and its material
// are exported. The race packer also reads the AIF1 node and its numbered flag.
export async function createCar({glb,artwork=localArt,bakedWrap,loadModel}={}){
  const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  if(!glb)glb=await (await fetch('./assets/chassis-low.glb')).arrayBuffer()
  const {scene:car}=await loader.parseAsync(glb,'')
  const shell=car.getObjectByName('BODY_1'),paint=shell.material
  if(paint.name!=='AIF1_Wrap')throw Error('Missing LC26 paint surface')
  const credits=car.getObjectByName('LC26').userData.credits
  const blank=paint.clone(),panels=[]
  car.name='AIF1'
  Object.assign(car.userData,{chassis:'chassis-low',credits,livery:null})
  car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    if(o.material===paint)panels.push(o)
  })
  const original=panels.map(o=>o.geometry)
  const layouts=new Map()
  const models=new Map()
  let active=car
  async function originalModel(key){
    const bytes=await loadModel(key)
    const {scene}=await loader.parseAsync(bytes,'')
    scene.traverse(o=>{if(o.isMesh)o.castShadow=o.receiveShadow=true})
    return {scene,bytes}
  }
  let revision=0,current=null,exported,originalArt=null

  // Always derive a layout from the pristine coordinates. In particular,
  // switching from numbers to an illustration must not mirror a second time.
  function geometry(mode){
    if(mode===null)return original
    if(!layouts.has(mode)){
      const active=panels.map(o=>o.geometry)
      try{
        panels.forEach((o,i)=>{o.geometry=original[i]})
        if(mode==='fantasque')unwrapRaceCar(car,fantasque)
        else if(mode==='autumn')unwrapRaceCar(car,autumn)
        else{
          separateWrapUV(shell)
          alignRaceWrap(shell,mode==='numbers',mode==='art')
        }
        layouts.set(mode,panels.map(o=>o.geometry))
      }finally{
        panels.forEach((o,i)=>{o.geometry=active[i]})
      }
    }
    return layouts.get(mode)
  }

  async function setLivery(key,custom){
    const special=key===edition
    if(key!==null&&!special&&!Object.hasOwn(teams,key)&&!Object.hasOwn(personal,key))throw Error('Unknown livery')
    const team=special?autumnTeam:teams[key]??personal[key]
    const id=++revision
    if(team?.layout==='s01'){
      if(!models.has(key)){
        const task=originalModel(key)
        models.set(key,task)
        task.catch(()=>models.delete(key))
      }
      const [{scene,bytes},blob]=await Promise.all([models.get(key),artwork(key).catch(()=>null)])
      if(id!==revision)return false
      active=scene
      current=key
      originalArt=blob?{blob,credit:team.credit}:null
      exported=bytes
      return true
    }
    const baked=team&&!special&&!custom?.blob&&await bakedWrap?.(key)
    let blob=null
    if(team){
      try{blob=custom?.blob??await artwork(key)}
      catch(error){if(!baked)throw error}
    }
    if(id!==revision)return false
    let img=null
    if(baked)img=await createImageBitmap(baked)
    else if(blob){
      try{img=await createImageBitmap(blob)}
      catch(error){
        // A damaged bundled illustration should not prevent opening the car.
        // Reject manual replacements so the user keeps their previous wrap.
        if(custom?.blob)throw error
      }
    }
    try{
      if(id!==revision)return false
      const ship=team?.layout==='fantasque'
      const numbered=!!team&&!special&&!ship&&!img
      const mode=!team?null:ship?'fantasque':special?'autumn':numbered?'numbers':team.decal?'decal':'art'
      const next=geometry(mode)
      let map=null,panel=false
      if(special||ship){
        // The garage's own WebP already includes the frame and portrait crop.
        panel=blob?.type==='image/webp'&&img?.width===panelRect[2]&&img.height===panelRect[3]
        map=new T.CanvasTexture(ship?drawFantasque(team,img):drawWrap(img,{panel:custom?.panel||panel}))
        map.colorSpace=T.SRGBColorSpace
        map.flipY=false
        map.anisotropy=8
      }else if(baked){
        const canvas=document.createElement('canvas')
        canvas.width=img.width
        canvas.height=img.height
        canvas.getContext('2d').drawImage(img,0,0)
        map=wrapTexture(canvas)
      }else if(team)map=paintAtlas({...team,numbered},img)
      const previous=paint.map
      // Keep a stable material reference for the real-time reflection pass.
      paint.copy(map?racePaint(blank,map):blank)
      if(ship){
        paint.clearcoat=.35
        paint.roughness=.38
        paint.metalness=.10
      }
      if(special){
        paint.vertexColors=false
        paint.clearcoat=.22
        paint.roughness=.42
        paint.metalness=.12
      }
      panels.forEach((o,i)=>{o.geometry=next[i]})
      paint.needsUpdate=true
      if(previous&&previous!==blank.map)previous.dispose()
      const artist=numbered?'AIF1 team colours and numbers.':(img&&custom?.credit)||team?.credit
      originalArt=img&&blob?{blob,credit:artist,panel}:null
      Object.assign(car.userData,{livery:key,numbered,credits:credits+(artist?' '+artist:'')})
      current=key
      active=car
      exported=null
      return true
    }finally{img?.close()}
  }

  // One immutable result per selection. Sending a copy to the photo worker
  // leaves the original available for a subsequent model download.
  async function snapshot(){
    if(current===null)return glb
    if(!exported){
      const task=new GLTFExporter().parseAsync(car,{binary:true})
      exported=task
      task.catch(()=>{if(exported===task)exported=null})
    }
    return exported
  }
  return {car,get active(){return active},paint,setLivery,snapshot,get originalArt(){return originalArt}}
}
