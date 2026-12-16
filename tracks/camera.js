import {Vector3 as V,MathUtils} from 'three'

const up=new V(0,1,0)

export function pose(t,s,offset=0,outbound=false){
  const n=t.samples.length, u=((s%t.length+t.length)%t.length)*n/t.length
  const i=Math.floor(u),a=t.samples[i%n],b=t.samples[(i+1)%n]
  const k=j=>MathUtils.lerp(a[j],b[j],u-i)
  const forward=new V(k(4),k(5),k(6)).normalize()
  const left=up.clone().cross(forward).normalize()
  const f=u-i,trackStep=t.length/n
  const chord=f*(1-f),h=trackStep*chord
  const axis=j=>k(j)+chord*(1-2*f)*(a[j]-b[j])+h*((1-f)*a[j+3]-f*b[j+3])
  const p=new V(axis(1),axis(2),axis(3)).addScaledVector(left,offset)
  const tunnel=outbound&&t.pitUnderpass
  if(tunnel){
    const x=u*trackStep,j=Math.floor(x),d=tunnel.depth
    if(x>=tunnel.down&&x<tunnel.up){
      p.y+=MathUtils.lerp(d[j],d[j+1],x-j)
      forward.y+=d[j+1]-d[j]
      forward.normalize()
      const v=MathUtils.clamp((x-tunnel.crossStart)/(tunnel.crossEnd-tunnel.crossStart),0,1)
      return {p,left,forward,curve:k(8),passage:forward.clone().addScaledVector(left,780*v*v*(1-v)**2/(tunnel.crossEnd-tunnel.crossStart)).normalize()}
    }
  }
  return {p,left,forward,curve:k(8)}
}

export const following=mode=>mode==='chase'||mode==='orbit'

// Leave the whole chassis inside the frustum, but clip the mesh of a fence
// immediately in front of a low side camera on a street circuit.
export function orbitNear(offset){
  return MathUtils.clamp(offset.length()-3.25,.12,2.5)
}

// 26 米弦的中点落后赛车 1.5 米，平滑入弯且不依赖帧率。 A trailing chord filters heading even after a seek.
export function chaseView(pose,track,{p,passage},s,orbit){
  const direction=passage??pose(track,s+11.5).p.sub(pose(track,s-14.5).p).normalize()
  const grade=direction.y
  direction.y=0
  direction.normalize()
  if(orbit&&!passage){
    const target=p.clone().addScaledVector(up,.72)
    const eye=orbit.clone().applyAxisAngle(up,Math.atan2(direction.x,direction.z)).add(target)
    return [eye,target,s]
  }
  const eye=p.clone().addScaledVector(direction,-8.8).addScaledVector(up,2.85-8.8*grade)
  const target=p.clone().addScaledVector(direction,6).addScaledVector(up,.94+6*grade)
  return [eye,target,s]
}

export function freeOffset(forward){
  return forward.clone().multiplyScalar(-24).addScaledVector(up,23)
    .addScaledVector(new V().crossVectors(up,forward),12)
}

// Called after rendering, when the camera's world matrix is current.
export function markDriver(tag,cam,car,locked,color,name,speed,width,height){
  const distance=cam.position.distanceTo(car.position)
  tag.hidden=!locked||!car.visible||distance<15
  if(tag.hidden)return
  const screen=car.position.clone().project(cam)
  const gap=3.1*height*cam.projectionMatrix.elements[5]/(2*distance)
  tag.style.left=(1+screen.x)*width/2+'px'
  tag.style.top=(1-screen.y)*height/2-gap-8+'px'
  tag.style.setProperty('--car-color',color)
  const text=name.slice(0,14)+' · '+speed+' km/h'
  if(tag.textContent!==text)tag.textContent=text
}

// Translate the entire orbit rig. No spring on world position: even at high
// playback rates the car stays in frame. Only the small look-ahead is eased.
export function followRig(cam,target,p,forward,speed,lead,dt,snap){
  const distance=cam.position.distanceTo(target)
  const ahead=forward.clone().multiplyScalar(Math.min(.14*distance,Math.max(0,speed)*.075))
  lead.lerp(ahead,snap?1:1-Math.exp(-dt*7))
  const center=p.clone().add(lead).addScaledVector(up,.75)
  cam.position.add(center).sub(target)
  target.copy(center)
}

export function cameras(ctrl,cam,live){
  const local=cam.clone(),keys=new Set(),velocity=new V(),lead=new V()
  const lock=document.querySelector('#trackLock'),hint=document.querySelector('#hint')
  let mode,last=0,dt=0,locked=false,reset=true,lastTime=-1
  ctrl.rotateSpeed=.53
  ctrl.zoomSpeed=.85
  ctrl.panSpeed=.85
  ctrl.zoomToCursor=false
  function setLock(on){
    locked=on
    reset=true
    for(const key of keys)if(!key.startsWith('Shift'))keys.delete(key)
    velocity.set(0,0,0)
    lock.setAttribute('aria-pressed',String(on))
    lock.querySelector('span').textContent=on?'跟随中':'跟随车手'
    if(mode==='free'){
      ctrl.maxPolarAngle=on?1.48:Math.PI-.02
      ctrl.minDistance=on?5:1
      ctrl.enablePan=!on
      ctrl.update()
      hint.textContent=on?'拖动环绕 · 滚轮缩放 · 右键脱离':(live?'':'WASD 移动 · Q/E 升降 · Shift 加速 · ')+'双击复位'
      ctrl.dispatchEvent({type:'change'})
    }
  }
  lock.onclick=()=>setLock(!locked)
  ctrl.domElement.addEventListener('pointerdown',e=>{
    if(mode==='free'&&locked&&(e.button===2||e.button===0&&(e.ctrlKey||e.shiftKey||e.metaKey)))setLock(false)
  },true)
  function select(key){
    // Drain any residual drag before switching from the real camera to the
    // car-relative orbit camera, or it can rotate the next view on entry.
    if(ctrl.enableDamping){ctrl.enableDamping=false;ctrl.update()}
    keys.clear()
    mode=key
    ctrl.enabled=key!=='chase'
    ctrl.object=key==='orbit'?local:cam
    ctrl.enableDamping=key==='free'||key==='orbit'
    ctrl.dampingFactor=.18
    ctrl.enablePan=key!=='orbit'
    ctrl.minDistance=key==='orbit'?4:key==='free'?1:6
    ctrl.maxDistance=key==='orbit'?60:5000
    ctrl.maxPolarAngle=1.51
    ctrl.screenSpacePanning=key!=='free'
    if(key==='orbit'){
      const angle=new URLSearchParams(location.search).get('angle')
      if(angle==='side'||(!angle&&window.liveryDriver)){
        const scale=Math.max(1,1.56*innerHeight/innerWidth)
        local.position.set(4.95,1.03,1.45).multiplyScalar(scale)
      }else local.position.set(0,3.6,-12)
      ctrl.target.set(0,0,0)
      ctrl.update()
    }
    hint.textContent=key==='orbit'?'拖动环绕 · 滚轮缩放 · 双击复位':'拖动旋转 · 右键平移 · 滚轮缩放 · 双击复位'
    setLock(key==='free')
  }
  window.addEventListener('keydown',e=>{
    if(mode!=='free'||e.ctrlKey||e.metaKey||e.altKey||e.target.matches('input:not([type=range]),textarea,[contenteditable]'))return
    if(e.code==='KeyF'&&!e.repeat){setLock(!locked);return}
    if(!live&&/^Key[WASDQE]$/.test(e.code)){
      if(locked)setLock(false)
      keys.add(e.code)
    }
    if(!live&&e.code.startsWith('Shift'))keys.add(e.code)
  })
  window.addEventListener('keyup',e=>keys.delete(e.code))
  window.addEventListener('blur',()=>{keys.clear();velocity.set(0,0,0)})
  function move(t){
    dt=Math.max(0,Math.min(.075,(t-last)*.001))
    last=t
    if(!ctrl.enableDamping)return
    ctrl.dampingFactor=1-Math.exp(-dt*13)
    if(mode==='free'&&!locked&&(keys.size||velocity.lengthSq()>.001)){
      const axis=(a,b)=>Number(keys.has('Key'+a))-Number(keys.has('Key'+b))
      const fast=keys.has('ShiftLeft')||keys.has('ShiftRight')
      const move=cam.getWorldDirection(new V()).multiplyScalar(axis('W','S'))
        .addScaledVector(new V().setFromMatrixColumn(cam.matrixWorld,0),axis('D','A'))
        .addScaledVector(up,axis('E','Q')).normalize()
        .multiplyScalar(Math.max(32,ctrl.getDistance()*1.2)*(fast?3:1))
      velocity.lerp(move,1-Math.exp(-dt*12))
      cam.position.addScaledVector(velocity,dt)
      ctrl.target.addScaledVector(velocity,dt)
    }
    ctrl.update()
    if(mode==='orbit'){
      const near=orbitNear(local.position)
      if(cam.near!==near){cam.near=near;cam.updateProjectionMatrix()}
    }
  }
  function follow(p,forward,speed,time){
    if(mode!=='free'||!locked)return
    followRig(cam,ctrl.target,p,forward,speed,lead,dt,reset||time<lastTime||time-lastTime>.5)
    reset=false
    lastTime=time
  }
  return {select,move,follow,refocus:()=>setLock(true),get locked(){return locked},offset:local.position}
}
