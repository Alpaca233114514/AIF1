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
  const _center=new T.Vector3(),_axis=new T.Vector3()
  const _projMatrix=new T.Matrix4(),_camFrustum=new T.Frustum()
  const _lightVP=new T.Matrix4(),_corner=new T.Vector3(),_sphere=new T.Sphere(new T.Vector3(),3.6)
  const _hidden=[]
  let active,epoch=0,sections=0,step=0,capacity=2,lastIndex=-1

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
    lastIndex=-1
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
    _center.fromArray(sample,1)
    lens.position.copy(_center).addScaledVector(light,800)
    lens.lookAt(_center)
    lens.updateMatrixWorld()
    // 投影对齐同一像素网格，避免切换时阴影跳动。 Snap to a shared light-space grid.
    const pitch=2*radius/size
    for(const axis of [0,1]){
      _axis.setFromMatrixColumn(lens.matrixWorld,axis)
      const d=lens.position.dot(_axis)
      lens.position.addScaledVector(_axis,Math.round(d/pitch)*pitch-d)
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
    if(!tiles.has(index)){bake(index,light);lastIndex=-1}
    if(index!==lastIndex){
      const here=tiles.get(index)
      tiles.delete(index)
      tiles.set(index,here)
      farMap.value=here.target.depthTexture
      farMatrix.value.copy(here.matrix)
      lastIndex=index
    }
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
  // 跟车视角按可见接收区裁剪阴影贴图，并临时隐藏射不到的画外车辆。
  // Crop the shadow pass to visible receivers and hide offscreen cars whose shadow misses.
  function draw(scene,camera,sun,cars,renderFn){
    const shadow=sun?.shadow,map=shadow?.map
    if(!renderer.shadowMap.enabled||!sun?.castShadow||!map||!camera?.isPerspectiveCamera){
      renderFn?renderFn(scene,camera):renderer.render(scene,camera)
      return {scissored:false,culled:0}
    }
    camera.updateMatrixWorld()
    sun.updateMatrixWorld()
    sun.target.updateMatrixWorld()
    shadow.updateMatrices(sun)
    _lightVP.copy(shadow.matrix)
    _projMatrix.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse)
    _camFrustum.setFromProjectionMatrix(_projMatrix)

    const cutFar=Math.min(camera.far,range.y+12)
    const near=camera.near
    const tanY=Math.tan(T.MathUtils.degToRad(camera.fov*.5))
    const tanX=tanY*camera.aspect
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity
    for(const z of [near,cutFar]){
      const hy=tanY*z,hx=tanX*z
      for(const sy of [-1,1])for(const sx of [-1,1]){
        _corner.set(sx*hx,sy*hy,-z).applyMatrix4(camera.matrixWorld).applyMatrix4(_lightVP)
        if(_corner.x<minX)minX=_corner.x
        if(_corner.x>maxX)maxX=_corner.x
        if(_corner.y<minY)minY=_corner.y
        if(_corner.y>maxY)maxY=_corner.y
      }
    }
    const w=shadow.mapSize.x,h=shadow.mapSize.y,pad=4
    const x0=Math.max(0,Math.floor(minX*w)-pad)
    const y0=Math.max(0,Math.floor(minY*h)-pad)
    const x1=Math.min(w,Math.ceil(maxX*w)+pad)
    const y1=Math.min(h,Math.ceil(maxY*h)+pad)
    let scissored=false
    if(x1<=x0||y1<=y0){
      map.scissor.set(0,0,1,1)
      map.scissorTest=true
      scissored=true
    }else if((x1-x0)*(y1-y0)<w*h*.92){
      map.scissor.set(x0,y0,x1-x0,y1-y0)
      map.scissorTest=true
      scissored=true
    }
    const spanX=Math.max(1,shadow.camera.right-shadow.camera.left)
    const spanY=Math.max(1,shadow.camera.top-shadow.camera.bottom)
    const radX=3.6/spanX,radY=3.6/spanY
    _hidden.length=0
    if(cars){
      for(let i=0;i<cars.length;i++){
        const car=cars[i]
        if(!car.visible)continue
        _sphere.center.copy(car.position)
        _sphere.center.y+=.6
        if(_camFrustum.intersectsSphere(_sphere))continue
        _corner.copy(_sphere.center).applyMatrix4(_lightVP)
        if(_corner.x+radX<minX||_corner.x-radX>maxX||_corner.y+radY<minY||_corner.y-radY>maxY){
          car.visible=false
          _hidden.push(car)
        }
      }
    }
    const culled=_hidden.length
    try{
      renderFn?renderFn(scene,camera):renderer.render(scene,camera)
    }finally{
      for(let i=0;i<_hidden.length;i++)_hidden[i].visible=true
      _hidden.length=0
      if(scissored)map.scissorTest=false
    }
    return {scissored,culled}
  }
  return {receive,prepare,reset,dispose,range,closeView,draw}
}
