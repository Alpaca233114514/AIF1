import {Vector3 as V,MathUtils} from 'three'

const up=new V(0,1,0)
const _pA=new V(),_pB=new V(),_dir=new V(),_ahead=new V(),_center=new V(),_tmpA=new V(),_tmpB=new V(),_screen=new V()
const _poseA={p:new V(),left:new V(),forward:new V(),curve:0}
const _poseB={p:new V(),left:new V(),forward:new V(),curve:0}

// 零分配采样轨道姿态，供高频回放循环复用。 Reuse output vectors in the hot playback loop.
export function poseInto(out,t,s,offset=0,outbound=false){
  const n=t.samples.length,u=((s%t.length+t.length)%t.length)*n/t.length
  const i=Math.floor(u),a=t.samples[i%n],b=t.samples[(i+1)%n]
  const f=u-i,trackStep=t.length/n
  const fx=a[4]+(b[4]-a[4])*f,fy=a[5]+(b[5]-a[5])*f,fz=a[6]+(b[6]-a[6])*f
  const forward=out.forward.set(fx,fy,fz).normalize()
  const left=out.left.crossVectors(up,forward).normalize()
  const chord=f*(1-f),h=trackStep*chord,cf=chord*(1-2*f),f1=1-f
  const px=a[1]+(b[1]-a[1])*f+cf*(a[1]-b[1])+h*(f1*a[4]-f*b[4])
  const py=a[2]+(b[2]-a[2])*f+cf*(a[2]-b[2])+h*(f1*a[5]-f*b[5])
  const pz=a[3]+(b[3]-a[3])*f+cf*(a[3]-b[3])+h*(f1*a[6]-f*b[6])
  const p=out.p.set(px,py,pz).addScaledVector(left,offset)
  out.curve=a[8]+(b[8]-a[8])*f
  out.passage=undefined
  const tunnel=outbound&&t.pitUnderpass
  if(tunnel){
    const x=u*trackStep,j=Math.floor(x),d=tunnel.depth
    if(x>=tunnel.down&&x<tunnel.up){
      p.y+=d[j]+(d[j+1]-d[j])*(x-j)
      forward.y+=d[j+1]-d[j]
      forward.normalize()
      const v=MathUtils.clamp((x-tunnel.crossStart)/(tunnel.crossEnd-tunnel.crossStart),0,1)
      out.passage=(out._passage||(out._passage=new V())).copy(forward)
        .addScaledVector(left,780*v*v*(1-v)**2/(tunnel.crossEnd-tunnel.crossStart)).normalize()
    }
  }
  return out
}

export function pose(t,s,offset=0,outbound=false){
  const out={p:new V(),left:new V(),forward:new V(),curve:0}
  poseInto(out,t,s,offset,outbound)
  if(out.passage===undefined)delete out.passage
  return out
}

export const following=mode=>mode==='chase'||mode==='orbit'

// Leave the whole chassis inside the frustum, but clip the mesh of a fence
// immediately in front of a low side camera on a street circuit.
export function orbitNear(offset){
  return MathUtils.clamp(offset.length()-3.25,.12,2.5)
}

// 26 米弦的中点落后赛车 1.5 米，平滑入弯且不依赖帧率。 A trailing chord filters heading even after a seek.
export function chaseViewInto(outEye,outTarget,poseFn,track,{p,passage},s,orbit){
  let direction
  if(passage){
    direction=_dir.copy(passage)
  }else{
    const a=poseFn===pose?poseInto(_poseA,track,s+11.5):poseFn(track,s+11.5)
    const b=poseFn===pose?poseInto(_poseB,track,s-14.5):poseFn(track,s-14.5)
    direction=_dir.subVectors(a.p,b.p).normalize()
  }
  const grade=direction.y
  direction.y=0
  direction.normalize()
  if(orbit&&!passage){
    outTarget.copy(p).addScaledVector(up,.72)
    outEye.copy(orbit).applyAxisAngle(up,Math.atan2(direction.x,direction.z)).add(outTarget)
    return s
  }
  outEye.copy(p).addScaledVector(direction,-8.8).addScaledVector(up,2.85-8.8*grade)
  outTarget.copy(p).addScaledVector(direction,6).addScaledVector(up,.94+6*grade)
  return s
}

export function chaseView(poseFn,track,point,s,orbit){
  const eye=new V(),target=new V()
  chaseViewInto(eye,target,poseFn,track,point,s,orbit)
  return [eye,target,s]
}

export function freeOffset(forward){
  return forward.clone().multiplyScalar(-24).addScaledVector(up,23)
    .addScaledVector(_tmpA.crossVectors(up,forward),12)
}

// Called after rendering, when the camera's world matrix is current.
export function markDriver(tag,cam,car,locked,color,name,speed,width,height){
  const distance=cam.position.distanceTo(car.position)
  tag.hidden=!locked||!car.visible||distance<15
  if(tag.hidden)return
  _screen.copy(car.position).project(cam)
  const gap=3.1*height*cam.projectionMatrix.elements[5]/(2*distance)
  tag.style.left=(1+_screen.x)*width/2+'px'
  tag.style.top=(1-_screen.y)*height/2-gap-8+'px'
  if(tag._color!==color){tag._color=color;tag.style.setProperty('--car-color',color)}
  const text=name.slice(0,14)+' · '+speed+' km/h'
  if(tag.textContent!==text)tag.textContent=text
}

// Translate the entire orbit rig. No spring on world position: even at high
// playback rates the car stays in frame. Only the small look-ahead is eased.
export function followRig(cam,target,p,forward,speed,lead,dt,snap){
  const distance=cam.position.distanceTo(target)
  _ahead.copy(forward).multiplyScalar(Math.min(.14*distance,Math.max(0,speed)*.075))
  lead.lerp(_ahead,snap?1:1-Math.exp(-dt*7))
  _center.copy(p).add(lead).addScaledVector(up,.75)
  cam.position.add(_center).sub(target)
  target.copy(_center)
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
      const move=_tmpA.copy(cam.getWorldDirection(_pA)).multiplyScalar(axis('W','S'))
        .addScaledVector(_tmpB.setFromMatrixColumn(cam.matrixWorld,0),axis('D','A'))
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
