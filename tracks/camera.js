import {Vector3 as V,MathUtils} from 'three'

const up=new V(0,1,0)

export function pose(t,s,offset=0){
  const n=t.samples.length, u=((s%t.length+t.length)%t.length)*n/t.length
  const i=Math.floor(u),a=t.samples[i%n],b=t.samples[(i+1)%n]
  const k=j=>MathUtils.lerp(a[j],b[j],u-i)
  const forward=new V(k(4),k(5),k(6)).normalize()
  const left=up.clone().cross(forward).normalize()
  const f=u-i,trackStep=t.length/n
  const chord=f*(1-f),h=trackStep*chord
  const axis=j=>k(j)+chord*(1-2*f)*(a[j]-b[j])+h*((1-f)*a[j+3]-f*b[j+3])
  return {p:new V(axis(1),axis(2),axis(3)).addScaledVector(left,offset),left,forward,curve:k(8)}
}

export const following=mode=>mode==='chase'||mode==='orbit'

// 26 米弦的中点落后赛车 1.5 米，平滑入弯且不依赖帧率。 A trailing chord filters heading even after a seek.
export function chaseView(pose,track,{p},s,orbit){
  const direction=pose(track,s+11.5).p.sub(pose(track,s-14.5).p).normalize()
  const grade=direction.y
  direction.y=0
  direction.normalize()
  if(orbit){
    const target=p.clone().addScaledVector(up,.72)
    const eye=orbit.clone().applyAxisAngle(up,Math.atan2(direction.x,direction.z)).add(target)
    return [eye,target,s]
  }
  const eye=p.clone().addScaledVector(direction,-8.8).addScaledVector(up,2.85-8.8*grade)
  const target=p.clone().addScaledVector(direction,6).addScaledVector(up,.94+6*grade)
  return [eye,target,s]
}

export function cameras(ctrl,cam,live){
  // 环绕机位只存相对车身的偏移。 Orbit controls edit a local offset, never the rendered pose.
  const local=cam.clone(),keys=new Set()
  let mode,last=0
  ctrl.rotateSpeed=.45
  ctrl.zoomSpeed=.7
  ctrl.panSpeed=.75
  ctrl.zoomToCursor=false
  function select(key){
    mode=key
    keys.clear()
    ctrl.enabled=key!=='chase'
    ctrl.object=key==='orbit'?local:cam
    ctrl.enablePan=key!=='orbit'
    ctrl.minDistance=key==='orbit'?4:key==='free'?1:6
    ctrl.maxDistance=key==='orbit'?42:5000
    ctrl.maxPolarAngle=key==='free'?Math.PI-.02:1.51
    ctrl.screenSpacePanning=key!=='free'
    if(key==='orbit'){
      local.position.set(0,2.4,-9)
      ctrl.target.set(0,0,0)
      ctrl.update()
    }
    document.querySelector('#hint').textContent=key==='orbit'?'拖动环绕　滚轮缩放　双击复位':
      key==='free'?(live?'':'WASD 移动　Q / E 升降　')+'右键平移　拖动旋转　滚轮缩放　双击复位':
      '拖动旋转　右键平移　滚轮缩放　双击复位'
  }
  if(!live){
    window.addEventListener('keydown',e=>{
      if(mode!=='free'||e.ctrlKey||e.metaKey||e.altKey||e.target.matches('input,select'))return
      if(/^Key[WASDQE]$/.test(e.code))keys.add(e.code)
    })
    window.addEventListener('keyup',e=>keys.delete(e.code))
    window.addEventListener('blur',()=>keys.clear())
  }
  function move(t){
    const dt=Math.max(0,Math.min(.05,(t-last)*.001))
    last=t
    if(!keys.size)return
    const axis=(a,b)=>Number(keys.has('Key'+a))-Number(keys.has('Key'+b))
    const delta=cam.getWorldDirection(new V()).multiplyScalar(axis('W','S'))
      .addScaledVector(new V().setFromMatrixColumn(cam.matrixWorld,0),axis('D','A'))
      .addScaledVector(up,axis('E','Q')).normalize()
      .multiplyScalar(dt*Math.max(12,ctrl.getDistance()*.85))
    cam.position.add(delta)
    ctrl.target.add(delta)
    ctrl.update()
  }
  return {select,move,offset:local.position}
}
