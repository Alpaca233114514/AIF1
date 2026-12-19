import * as T from 'three'

// 静态阴影按赛道里程分块，车辆只参与近景。 Cache scenery by track distance, keep cars dynamic.
export function shadowAtlas(renderer,{nearEnd=52,farStart=82,filter}={}){
  const tiles=new Map(),pending=new Set()
  const size=Math.min(2048,renderer.capabilities.maxTextureSize),radius=520
  const lens=new T.OrthographicCamera(-radius,radius,radius,-radius,1,1600)
  const depth=new T.MeshDepthMaterial({side:T.DoubleSide})
  const cutouts=new Map()
  const farMap={value:null},farMatrix={value:new T.Matrix4()},enabled={value:false}
  const range=new T.Vector2(nearEnd,farStart)
  const scenery=new T.Scene()
  let active,epoch=0,sections=0,step=0,capacity=2

  const lighting=T.ShaderChunk.lights_fragment_begin.replace(
    /directLight\.color \*= .*getShadow\( directionalShadowMap.*;/,
    line=>line.replace('getShadow( directionalShadowMap','aifShadow( getShadow( directionalShadowMap')
              .replace('] ) : 1.0;','] ) ) : 1.0;'))
  function receive(material){
    if(material.onBeforeCompile===patch)return
    material.onBeforeCompile=patch
    material.customProgramCacheKey=()=>'aif-shadow-1'
  }
  function patch(shader){
    if(filter)filter(shader)
    Object.assign(shader.uniforms,{farMap,farMatrix,farEnabled:enabled,shadowRange:{value:range}})
    shader.vertexShader='varying vec3 trackPosition;\n'+shader.vertexShader.replace(
      '#include <worldpos_vertex>',`#include <worldpos_vertex>
      #ifdef USE_INSTANCING
        trackPosition=(modelMatrix*instanceMatrix*vec4(transformed,1.)).xyz;
      #else
        trackPosition=(modelMatrix*vec4(transformed,1.)).xyz;
      #endif`)
    shader.fragmentShader=`
      varying vec3 trackPosition;
      uniform mat4 farMatrix;
      uniform sampler2D farMap;
      uniform bool farEnabled;
      uniform vec2 shadowRange;
      // 每个阴影采样点按接收面的斜率修正深度。 Project the receiver plane onto each shadow texel.
      vec2 receiverSlope(vec3 coord,vec2 size){
        vec3 plane=cross(dFdx(coord),dFdy(coord));
        if(abs(plane.z)<1e-16)return vec2(0.);
        return clamp(-plane.xy/(plane.z*size),vec2(-.003),vec2(.003));
      }
      float aifShadow(float local){
        if(!farEnabled)return local;
        float d=distance(cameraPosition,trackPosition);
        vec3 uv=(farMatrix*vec4(trackPosition,1.)).xyz*.5+.5;
        vec2 slope=receiverSlope(uv,vec2(${size}.));
        if(d<shadowRange.x)return local;
        vec2 edge=abs(uv.xy-.5);
        float weight=(1.-smoothstep(.45,.495,max(edge.x,edge.y)))*(1.-smoothstep(290.,390.,d));
        float farLight=1.;
        if(weight>0.){
          vec2 pixel=uv.xy*float(${size})-.5;
          vec2 f=fract(pixel);
          ivec2 p=ivec2(floor(pixel));
          float z=uv.z-.00016-dot(f,slope);
          float a=step(z,texelFetch(farMap,p,0).r);
          float b=step(z+slope.x,texelFetch(farMap,p+ivec2(1,0),0).r);
          float c=step(z+slope.y,texelFetch(farMap,p+ivec2(0,1),0).r);
          float e=step(z+slope.x+slope.y,texelFetch(farMap,p+ivec2(1,1),0).r);
          farLight=mix(1.,mix(mix(a,b,f.x),mix(c,e,f.x),f.y),weight);
        }
        return mix(local,farLight,smoothstep(shadowRange.x,shadowRange.y,d));
      }
    `+shader.fragmentShader.replace('#include <lights_fragment_begin>',lighting)
  }
  function clear(){
    epoch++
    pending.clear()
    for(const tile of tiles.values())tile.target.dispose()
    tiles.clear()
    for(const material of cutouts.values())material.dispose()
    cutouts.clear()
    scenery.clear()
    active=null
    enabled.value=false
    farMap.value=null
  }
  function dispose(){
    clear()
    depth.dispose()
  }
  function reset(circuit){
    if(active===circuit)return
    clear()
    active=circuit
    sections=Math.ceil(circuit.t.length/220)
    step=circuit.t.length/sections
    circuit.model.updateMatrixWorld(true)
    circuit.model.traverse(o=>{
      if(!o.isMesh||!o.castShadow)return
      // 远景也按叶片轮廓投影。 Preserve foliage cutouts in the distant pass.
      const m=o.material
      if(m.alphaTest>0&&!cutouts.has(m)){
        cutouts.set(m,new T.MeshDepthMaterial({side:T.DoubleSide,map:m.map,alphaTest:m.alphaTest}))
      }
      const proxy=new T.Mesh(o.geometry,cutouts.get(m)||depth)
      proxy.matrixAutoUpdate=false
      proxy.matrix.copy(o.matrixWorld)
      scenery.add(proxy)
    })
  }
  function bake(index,light){
    const rows=active.t.samples
    const sample=rows[Math.floor((index+.5)*rows.length/sections)]
    const center=new T.Vector3().fromArray(sample,1)
    lens.position.copy(center).addScaledVector(light,800)
    lens.lookAt(center)
    lens.updateMatrixWorld()
    // 投影对齐同一像素网格，避免切换时阴影跳动。 Snap to a shared light-space grid.
    const pitch=2*radius/size
    for(const axis of [0,1]){
      const v=new T.Vector3().setFromMatrixColumn(lens.matrixWorld,axis)
      const d=lens.position.dot(v)
      lens.position.addScaledVector(v,Math.round(d/pitch)*pitch-d)
    }
    lens.updateMatrixWorld()
    let target
    if(tiles.size>=capacity){
      const first=tiles.keys().next().value
      target=tiles.get(first).target
      tiles.delete(first)
    }else{
      target=new T.WebGLRenderTarget(size,size,{depthTexture:new T.DepthTexture(size,size),format:T.RedFormat})
    }
    const old=renderer.getRenderTarget()
    renderer.setRenderTarget(target)
    try{renderer.render(scenery,lens)}finally{renderer.setRenderTarget(old)}
    const matrix=new T.Matrix4().multiplyMatrices(lens.projectionMatrix,lens.matrixWorldInverse)
    tiles.set(index,{target,matrix})
  }
  function prepare(circuit,s,light,split,ahead){
    reset(circuit)
    enabled.value=Number.isFinite(s)
    if(!enabled.value)return
    capacity=split?4:2
    const section=distance=>((Math.floor(distance/step)%sections)+sections)%sections
    const index=section(s)
    if(!tiles.has(index))bake(index,light)
    const here=tiles.get(index)
    tiles.delete(index)
    tiles.set(index,here)
    farMap.value=here.target.depthTexture
    farMatrix.value.copy(here.matrix)
    const next=ahead?ahead.map(section).find(i=>i!==index):(index+1)%sections,token=epoch
    if(next===undefined)return
    if(!tiles.has(next)&&!pending.has(next)&&window.requestIdleCallback){
      pending.add(next)
      window.requestIdleCallback(deadline=>{
        if(epoch!==token)return
        pending.delete(next)
        if(deadline.timeRemaining()<6||!tiles.has(index)||tiles.has(next)||!enabled.value)return
        if(tiles.size>=capacity&&tiles.keys().next().value===index)return
        bake(next,light)
      })
    }
  }
  function closeView(distance=0){
    if(distance===null){
      range.set(nearEnd,farStart)
      return null
    }
    // 给前移和像素对齐留余量。 Keep the blend inside the shifted, texel-snapped frustum.
    const span=Math.max(32,Math.ceil(distance)+14)
    range.set(span-13,span-5)
    return {span,lead:4}
  }
  const frustum=new T.Frustum(),matrix=new T.Matrix4(),ray=new T.Vector3()
  const hidden=[],corner=new T.Vector3(),bounds=new T.Box2(),point=new T.Vector2()
  function intersects(car,padding){
    // 沿光线求车体包围球进入视锥的区间。 Keep offscreen cars whose shadows can enter the view.
    let start=0,end=Infinity
    for(const plane of frustum.planes){
      const d=plane.distanceToPoint(car.position)+padding
      const slope=plane.normal.dot(ray)
      if(slope>0)start=Math.max(start,-d/slope)
      else if(slope<0)end=Math.min(end,-d/slope)
      else if(d<0)return false
      if(start>end)return false
    }
    return true
  }
  function crop(camera,sun,map){
    // 仅清绘可见接收区，保留原阴影像素网格和滤波边界。 Crop writes without changing texel pitch.
    sun.updateMatrixWorld()
    sun.target.updateMatrixWorld()
    sun.shadow.updateMatrices(sun)
    const lens=sun.shadow.camera
    matrix.multiplyMatrices(lens.projectionMatrix,lens.matrixWorldInverse)
    bounds.makeEmpty()
    const radius=range.y
    for(const z of [0,radius])for(const x of [-1,1])for(const y of [-1,1]){
      corner.set(x,y,.5).applyMatrix4(camera.projectionMatrixInverse)
      corner.multiplyScalar(-z/corner.z).applyMatrix4(camera.matrixWorld).applyMatrix4(matrix)
      bounds.expandByPoint(point.set(corner.x,corner.y))
    }
    const {width:w,height:h}=map
    corner.copy(camera.position).applyMatrix4(matrix)
    const r=radius/lens.right
    const left=Math.max(0,Math.floor((1+Math.max(bounds.min.x,corner.x-r))*w/2)-5)
    const bottom=Math.max(0,Math.floor((1+Math.max(bounds.min.y,corner.y-r))*h/2)-5)
    const right=Math.min(w,Math.ceil((1+Math.min(bounds.max.x,corner.x+r))*w/2)+5)
    const top=Math.min(h,Math.ceil((1+Math.min(bounds.max.y,corner.y+r))*h/2)+5)
    map.scissor.set(left,bottom,right-left,top-bottom)
    map.scissorTest=true
  }
  function draw(camera,sun,cars,render){
    camera.updateMatrixWorld()
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse))
    ray.subVectors(sun.target.position,sun.position).normalize()
    const map=sun.shadow.map
    if(map&&enabled.value&&camera.isPerspectiveCamera)crop(camera,sun,map)
    try{
      for(const car of cars){
        if(!car.visible||intersects(car,4))continue
        hidden.push(car)
        car.visible=false
      }
      render()
    }finally{
      for(const car of hidden)car.visible=true
      hidden.length=0
      if(map)map.scissorTest=false
    }
  }
  return {receive,prepare,reset,dispose,range,closeView,draw}
}
