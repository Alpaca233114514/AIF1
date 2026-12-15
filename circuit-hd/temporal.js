import * as T from 'three'

const offsets=[[-.375,-.125],[.125,-.375],[.375,.125],[-.125,.375]]
export function continuous(previous,current){
  if(!previous||!current||!current.running||!previous.running)return false
  const dt=current.time-previous.time
  return dt>0&&dt<.16&&current.mode===previous.mode&&current.car===previous.car&&
    previous.width===current.width&&previous.height===current.height
}

// 历史帧的透明通道存正视距。 Store linear view depth in the history alpha channel.
const resolve=`
  varying vec2 uv0;
  uniform sampler2D colorTex,depthTex,history;
  uniform mat4 staticClip,toCar,carClip;
  uniform vec2 pixel,projection;
  uniform bool reuse,follow;
  void main(){
    vec3 color=texture2D(colorTex,uv0).rgb;
    float z=texture2D(depthTex,uv0).x*2.-1.;
    float distanceZ=projection.y/(z+projection.x);
    gl_FragColor=vec4(color,distanceZ);
    if(!reuse||z>=.9999999)return;
    vec4 clip=vec4(uv0*2.-1.,z,1.)*distanceZ;
    vec4 previous=staticClip*clip;
    // 主车单独重投影，避免把车漆拖到地面上。 Reproject the subject separately from the circuit.
    bool body=false;
    if(follow&&distanceZ<65.){
      vec3 local=(toCar*clip).xyz;
      body=abs(local.x)<1.1&&abs(local.z)<2.96&&local.y>.015&&local.y<1.28;
      if(body)previous=carClip*clip;
    }
    if(previous.w<=0.)return;
    vec2 uv=previous.xy/previous.w*.5+.5;
    if(any(lessThan(uv,pixel))||any(greaterThan(uv,1.-pixel)))return;
    vec4 old=texture2D(history,uv);
    float delta=abs(old.a-previous.w)/max(previous.w,.1);
    if(delta>.06)return;
    vec2 x=vec2(pixel.x,0.),y=vec2(0.,pixel.y);
    vec3 a=texture2D(colorTex,uv0-x).rgb,b=texture2D(colorTex,uv0+x).rgb;
    vec3 c=texture2D(colorTex,uv0-y).rgb,d=texture2D(colorTex,uv0+y).rgb;
    vec3 lo=min(color,min(min(a,b),min(c,d))),hi=max(color,max(max(a,b),max(c,d)));
    vec3 safe=clamp(old.rgb,lo,hi);
    float drift=length((uv-uv0)/pixel);
    float trust=(1.-smoothstep(.009,.06,delta))*mix(body?.53:.73,.12,smoothstep(2.,68.,drift));
    float mismatch=length(color-safe)/(.18+length(color)+length(safe));
    gl_FragColor.rgb=mix(color,safe,trust*(1.-smoothstep(.22,.68,mismatch)));
  }`

const present=`
  varying vec2 uv0;
  uniform sampler2D resolved;
  uniform vec2 pixel;
  uniform vec3 sunView;
  uniform vec2 rayScale;
  float valley(float a,float b,float z){
    float radius=clamp(z*.033,.09,.72);
    vec2 stepZ=clamp((z-vec2(a,b))/radius,-1.,1.);
    return max(0.,stepZ.x+stepZ.y-.12);
  }
  void main(){
    vec4 center=texture2D(resolved,uv0);
    vec3 c=center.rgb;
    float z=center.a;
    vec2 x=vec2(pixel.x,0.),y=vec2(0.,pixel.y);
    vec3 around=.25*(texture2D(resolved,uv0-x).rgb+texture2D(resolved,uv0+x).rgb+
                     texture2D(resolved,uv0-y).rgb+texture2D(resolved,uv0+y).rgb);
    vec3 sharpen=clamp((c-around)*.21,-.13*c,.13*c);
    c+=sharpen+.035*max(around-1.8,vec3(0.));
    if(z<40.){
      vec2 span=clamp(53./z,1.5,6.)*pixel;
      vec2 h=vec2(span.x,0.),v=vec2(0.,span.y);
      float occ=valley(texture2D(resolved,uv0-h).a,texture2D(resolved,uv0+h).a,z)
               +valley(texture2D(resolved,uv0-v).a,texture2D(resolved,uv0+v).a,z);
      c*=1.-min(.19,.095*occ)*(1.-smoothstep(18.,40.,z));
    }
    vec3 ray=normalize(vec3((uv0*2.-1.)*rayScale,-1.));
    float halo=pow(max(0.,dot(ray,sunView)),12.);
    float mist=(1.-exp(-.00064*z))*(1.-smoothstep(780.,1450.,z));
    c=mix(c,vec3(.53,.63,.77)+halo*vec3(1.,.63,.31),mist*.61);
    vec2 edge=uv0*2.-1.;
    gl_FragColor=vec4(c*(1.-.065*dot(edge,edge)),1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`

export function temporal(web,sun){
  const source=new T.WebGLRenderTarget(1,1,{type:T.HalfFloatType,
    depthTexture:new T.DepthTexture(1,1),samples:Math.min(web.capabilities.maxSamples,2)})
  const history=[0,1].map(()=>new T.WebGLRenderTarget(1,1,{type:T.HalfFloatType,depthBuffer:false}))
  const full=new T.PlaneGeometry(2,2),lens=new T.OrthographicCamera(-1,1,1,-1,0,1)
  const matrix=()=>({value:new T.Matrix4()})
  const uniforms={
    colorTex:{value:source.texture},depthTex:{value:source.depthTexture},history:{value:null},resolved:{value:null},
    projection:{value:new T.Vector2()},pixel:{value:new T.Vector2()},staticClip:matrix(),toCar:matrix(),carClip:matrix(),
    sunView:{value:new T.Vector3()},rayScale:{value:new T.Vector2()},
    reuse:{value:false},follow:{value:false}
  }
  const pass=fragmentShader=>new T.Mesh(full,new T.ShaderMaterial({
    uniforms,depthWrite:false,depthTest:false,fragmentShader,
    vertexShader:`varying vec2 uv0;
      void main(){uv0=uv;gl_Position=vec4(position.xy,0.,1.);}`
  }))
  const blend=pass(resolve),output=pass(present)
  const previousVP=new T.Matrix4(),previousCar=new T.Matrix4(),vp=new T.Matrix4(),inverse=new T.Matrix4()
  let previous=null,phase=0,slot=0
  function reset(){previous=null;phase=0}
  function draw(scene,cam,frame){
    const {width,height}=web.domElement
    if(!frame||width*height>1500000||web.getScissorTest()){
      reset()
      web.render(scene,cam)
      return
    }
    const current={...frame,width,height}
    const reuse=continuous(previous,current)
    if(!reuse)phase=0
    source.setSize(width,height)
    for(const target of history)target.setSize(width,height)
    cam.updateMatrixWorld()
    vp.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse)
    inverse.copy(vp).invert()
    uniforms.staticClip.value.multiplyMatrices(previousVP,inverse)
    if(frame.car){
      frame.car.updateWorldMatrix(true,false)
      uniforms.toCar.value.copy(frame.car.matrixWorld).invert().multiply(inverse)
      uniforms.carClip.value.multiplyMatrices(previousVP,previousCar).multiply(uniforms.toCar.value)
    }
    const e=cam.projectionMatrix.elements,savedX=e[8],savedY=e[9]
    uniforms.projection.value.set(e[10],e[14])
    uniforms.rayScale.value.set(1/e[0],1/e[5])
    if(sun)uniforms.sunView.value.subVectors(sun.position,sun.target.position).transformDirection(cam.matrixWorldInverse)
    uniforms.pixel.value.set(1/width,1/height)
    uniforms.follow.value=!!frame.car
    uniforms.reuse.value=reuse
    uniforms.history.value=history[1-slot].texture
    uniforms.resolved.value=history[slot].texture
    const old=web.getRenderTarget()
    try{
      if(reuse){
        const [x,y]=offsets[phase++%offsets.length]
        e[8]-=2*x/width;e[9]-=2*y/height
        cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert()
      }
      web.setRenderTarget(source)
      web.render(scene,cam)
      web.setRenderTarget(history[slot])
      web.render(blend,lens)
    }finally{
      e[8]=savedX;e[9]=savedY
      cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert()
      web.setRenderTarget(old)
    }
    web.render(output,lens)
    previousVP.copy(vp)
    if(frame.car)previousCar.copy(frame.car.matrixWorld)
    previous=current
    slot=1-slot
  }
  function dispose(){
    reset()
    source.dispose()
    for(const target of history)target.dispose()
    blend.material.dispose();output.material.dispose();full.dispose()
  }
  return {draw,reset,dispose}
}
