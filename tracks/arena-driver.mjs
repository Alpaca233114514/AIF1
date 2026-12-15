import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

const navy=0x16233b, white=0xf4f6fa, amber=0xffad22, rubber=0x0a1018
const up=new T.Vector3(0,1,0)

// 每个刚体合并成一张网格，全车阵共享。 Batch by moving part before cloning the grid.
function part(parent,name,geometry,roughness=.72) {
  const pieces=geometry.map(([shape,color])=>{
    const rgb=new T.Color(color)
    const data=new Float32Array(shape.attributes.position.count*3)
    for(let i=0;i<data.length;i+=3)rgb.toArray(data,i)
    shape.setAttribute('color',new T.BufferAttribute(data,3))
    return shape
  })
  const mesh=new T.Mesh(mergeGeometries(pieces),new T.MeshStandardMaterial({vertexColors:true,roughness}))
  mesh.name=name
  parent.add(mesh)
  return mesh
}

function oval(x,y,z,w,h,d) {
  return new T.SphereGeometry(1,16,12).scale(w,h,d).translate(x,y,z)
}

export function seatDriver(base) {
  const body=base.getObjectByName('BODY'), wheel=base.getObjectByName('STEER_BASE')
  const suit=[[oval(0,0,0,.171,.245,.106).rotateX(-.54).translate(0,.392,.066),navy],
    [oval(0,.545,-.03,.174,.076,.104),rubber],[oval(0,.61,-.065,.083,.099,.079),navy]]
  const gloves=[]
  for(const side of [-1,1]){
    suit.push([oval(side*.137,.514,.008,.065,.073,.075),navy],
      [new T.BoxGeometry(.047,.27,.018).rotateX(-.59).translate(side*.087,.438,.135),amber])
    gloves.push([oval(side*.124,0,-.025,.041,.057,.045),white],
      [oval(side*.105,.019,-.055,.026,.024,.029),navy],
      [oval(side*.124,0,-.066,.03,.018,.007),amber])
    for(const segment of ['Upper','Fore']){
      const radius=segment==='Upper'?.051:.043
      part(body,segment+side,[[new T.CapsuleGeometry(radius,1-2*radius,4,10),navy]])
    }
  }
  part(body,'RaceSuit',suit)
  part(wheel,'Gloves',gloves)

  const shell=(r,start,span,top,height)=>new T.SphereGeometry(r,
    Math.ceil(7*span),Math.ceil(9*height),start,span,top,height)
    .scale(.133,.149,.162)
  const band=(r,top,h)=>shell(r,0,2*Math.PI,top,h)
  const helmet=part(body,'Helmet',[
    [band(1,0,2.39),white],[band(1.005,2.35,.17),rubber],
    [band(1.012,1.86,.13),navy],[band(1.014,1.99,.045),amber],
    [shell(1.012,1.39,.36,0,1.22),navy],[shell(1.012,4.53,.36,0,1.88),navy],
    [shell(1.02,.18,2.78,1.16,.63),rubber],
    [shell(1.029,.21,2.72,1.19,.063),amber],
    [oval(0,-.072,.115,.085,.048,.048),white],
    [oval(0,-.073,.16,.035,.009,.005),rubber],
    ...[-1,1].map(s=>[oval(s*.134,.005,.028,.009,.023,.023),navy])
  ],.29)
  helmet.position.set(0,.742,-.074)
  const glass=part(helmet,'Visor',[[shell(1.032,.28,2.58,1.26,.46),0x173858]],.1)
  glass.material.metalness=.65
}

export function bindDriver(car) {
  const helmet=car.getObjectByName('Helmet')
  const wheel=car.parts.steering
  const arms=[-1,1].map(side=>({
    side, shoulder:new T.Vector3(.143*side,.51,.014),
    upper:car.getObjectByName('Upper'+side), fore:car.getObjectByName('Fore'+side)
  }))
  const wrist=new T.Vector3(), elbow=new T.Vector3(), axis=new T.Vector3()
  function link(mesh,a,b){
    mesh.position.lerpVectors(a,b,.5)
    axis.subVectors(b,a)
    mesh.scale.y=axis.length()+.03
    mesh.quaternion.setFromUnitVectors(up,axis.normalize())
  }
  return ({ay,ax})=>{
    helmet.rotation.set(T.MathUtils.clamp(-ax*.0016,-.035,.055),T.MathUtils.clamp(ay*.003,-.12,.12),0)
    for(const {side,shoulder,upper,fore} of arms){
      // 车身局部坐标下定位握点，跳转回放时也能同步。 Use the wheel pose directly, even after seeking.
      wrist.set(.124*side,0,-.046).applyQuaternion(wheel.quaternion).add(wheel.position)
      elbow.set(.196*side,.359+.43*(wrist.y-wheel.position.y),.216)
      link(upper,shoulder,elbow)
      link(fore,elbow,wrist)
    }
  }
}
