import {Vector3 as V,MathUtils} from 'three'

const up=new V(0,1,0)
const _pA=new V(),_pB=new V(),_dir=new V(),_tmpFwd=new V(),_tmpLeft=new V()
const _chordOutA={p:_pA,left:_tmpLeft,forward:_tmpFwd,curve:0}
const _chordOutB={p:_pB,left:_tmpLeft,forward:_tmpFwd,curve:0}

// 零分配版轨道采样，供每帧车辆姿态和相机复用。 Zero-alloc pose evaluation for render loops.
export function poseInto(t,s,offset,out){
  const samples=t.samples,n=samples.length,len=t.length
  const u=((s%len+len)%len)*n/len
  const i=Math.floor(u),f=u-i,i0=i%n,i1=(i+1)%n
  const a=samples[i0],b=samples[i1]
  const fx=a[4]+(b[4]-a[4])*f,fy=a[5]+(b[5]-a[5])*f,fz=a[6]+(b[6]-a[6])*f
  const forward=out.forward.set(fx,fy,fz).normalize()
  const left=out.left.crossVectors(up,forward).normalize()
  const chord=f*(1-f),h=len/n*chord,c1=chord*(1-2*f),mf=1-f
  const x=a[1]+(b[1]-a[1])*f+c1*(a[1]-b[1])+h*(mf*a[4]-f*b[4])
  const y=a[2]+(b[2]-a[2])*f+c1*(a[2]-b[2])+h*(mf*a[5]-f*b[5])
  const z=a[3]+(b[3]-a[3])*f+c1*(a[3]-b[3])+h*(mf*a[6]-f*b[6])
  out.p.set(x,y,z).addScaledVector(left,offset)
  out.curve=a[8]+(b[8]-a[8])*f
  return out
}

export function pose(t,s,offset=0){
  return poseInto(t,s,offset,{p:new V(),left:new V(),forward:new V(),curve:0})
}

export const following=mode=>mode==='chase'||mode==='orbit'

// 26 米弦的中点落后赛车 1.5 米，平滑入弯且不依赖帧率。 A trailing chord filters heading even after a seek.
export function chaseViewInto(poseFn,track,{p},s,orbit,eye,target){
  if(poseFn===pose&&track){
    poseInto(track,s+11.5,0,_chordOutA)
    poseInto(track,s-14.5,0,_chordOutB)
    _dir.subVectors(_pA,_pB).normalize()
  }else{
    _dir.copy(poseFn(track,s+11.5).p).sub(poseFn(track,s-14.5).p).normalize()
  }
  const grade=_dir.y
  _dir.y=0
  _dir.normalize()
  if(orbit){
    target.copy(p).addScaledVector(up,.72)
    eye.copy(orbit).applyAxisAngle(up,Math.atan2(_dir.x,_dir.z)).add(target)
    return [eye,target,s]
  }
  eye.copy(p).addScaledVector(_dir,-8.8).addScaledVector(up,2.85-8.8*grade)
  target.copy(p).addScaledVector(_dir,6).addScaledVector(up,.94+6*grade)
  return [eye,target,s]
}

export function chaseView(poseFn,track,point,s,orbit){
  return chaseViewInto(poseFn,track,point,s,orbit,new V(),new V())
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
