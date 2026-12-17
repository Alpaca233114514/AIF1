import * as T from 'three'
import {FullScreenQuad} from 'three/addons/postprocessing/Pass.js'

// The live renderer and the photo worker use the same softboxes.
const roomShader=`
   vec3 softbox(vec3 d,vec3 aim,vec2 halfsize,float penumbra,vec3 color){
     vec3 Z=normalize(aim);
     vec3 X=normalize(cross(Z,vec3(0.,1.,0.)));
     vec3 Y=cross(X,Z);
     vec2 uv=vec2(dot(d,X),dot(d,Y))/max(.001,dot(d,Z));
     vec2 dist=abs(uv)-halfsize;
     float edge=length(max(vec2(0.),dist))+min(max(dist.x,dist.y),0.);
     return color*step(.01,dot(d,Z))*(1.-smoothstep(-penumbra,penumbra,edge));
   }
   vec3 room(vec3 d,float dusk){
     vec3 cool=mix(vec3(.87,.92,1.),vec3(.53,.67,1.),dusk);
     vec3 rosy=mix(vec3(1.,.954,.913),vec3(1.,.68,.83),dusk);
     float y=d.y;
     vec3 sky=vec3(.064,.063,.085)*mix(1.,.29,dusk);
     sky+=cool*(.046+.377*smoothstep(-.28,.68,y))*(1.-.73*dusk);
     sky+=vec3(.042,.042,.052)*(1.-smoothstep(-.93,-.19,y))*(1.-.67*dusk);
     sky+=softbox(d,vec3(-1.,1.18,-.25),vec2(2.35,.233),.204,vec3(2.52,2.65,3.)*(1.-.37*dusk));
     sky+=softbox(d,vec3(1.,.89,-.52),vec2(1.86,.111),.103,rosy*3.45);
     sky+=softbox(d,vec3(.09,.92,-1.),vec2(1.2,.20),.123,cool*1.65);
     sky+=softbox(d,vec3(.85,.20,1.),vec2(.72,.38),.24,rosy*.86);
     sky+=softbox(d,vec3(-.21,1.,.11),vec2(.52,.40),.24,vec3(.85,.88,.93)*(1.-.54*dusk));
     sky+=softbox(d,vec3(-.56,.04,1.),vec2(.93,.036),.028,vec3(1.45,1.4,1.36));
     sky+=softbox(d,vec3(.88,.21,.65),vec2(.68,.039),.033,cool*1.42);
     return sky;
   }
`

// A sweep with two large diffusers and two narrow overhead strips.
// This is sampled only when the user switches the lighting rig.
export function panels(web){
 const scene=new T.Scene(),pm=new T.PMREMGenerator(web)
 const shader=new T.ShaderMaterial({
  side:T.BackSide,uniforms:{dusk:{value:0}},
  vertexShader:`varying vec3 dir;void main(){dir=position;
    gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
  fragmentShader:`
   varying vec3 dir;
   uniform float dusk;
   ${roomShader}
   void main(){
     vec3 sky=room(normalize(dir),dusk);
     gl_FragColor=vec4(sky,1.);
   }`
 })
 const ball=new T.Mesh(new T.SphereGeometry(11,40,30),shader)
 scene.add(ball)
 const cache=new Map()
 return dark=>{
   if(!cache.has(dark)){
     shader.uniforms.dusk.value=+dark
     cache.set(dark,pm.fromScene(scene,.015,.1,25))
   }
   return cache.get(dark).texture
 }
}
// Capture distance from the floor from below. The three falloffs let
// floor, tyre patches and the shadow of raised parts soften independently.
export function contact(web,scene){
 const camera=new T.OrthographicCamera(-2,2,4,-4,.05,7)
 camera.position.set(0,-2,0);camera.up.set(0,0,1);camera.lookAt(0,0,0)
 const depth=new T.ShaderMaterial({
   side:T.DoubleSide,
   vertexShader:`varying float h;void main(){vec4 w=modelMatrix*vec4(position,1.);h=w.y;
      gl_Position=projectionMatrix*viewMatrix*w;}`,
   fragmentShader:`varying float h;void main(){
     gl_FragColor=vec4(exp(-22.*max(h,0.)),exp(-4.75*max(h,0.)),exp(-1.7*max(h,0.)),1.);
   }`})
 const rt=new T.WebGLRenderTarget(768,1536,{generateMipmaps:true,minFilter:T.LinearMipmapLinearFilter})
 scene.overrideMaterial=depth
 web.setRenderTarget(rt);web.setClearColor(0x000000,0);web.clear()
 web.render(scene,camera);web.setRenderTarget(null)
 scene.overrideMaterial=null;depth.dispose()
 const mat=new T.ShaderMaterial({transparent:true,depthWrite:false,
   uniforms:{stamp:{value:rt.texture},low:{value:0}},
   vertexShader:`varying vec2 v;void main(){vec4 w=modelMatrix*vec4(position,1.);
      v=w.xz/vec2(4.,8.)+.5;
      gl_Position=projectionMatrix*viewMatrix*w;}`,
   fragmentShader:`varying vec2 v;uniform sampler2D stamp;uniform float low;
     vec3 blur(float scale){
       vec2 t=exp2(scale)/vec2(768.,1536.)*.68;
       vec3 soft=textureLod(stamp,v,scale).rgb*2.;
       soft+=textureLod(stamp,v+t,scale).rgb+textureLod(stamp,v-t,scale).rgb;
       soft+=textureLod(stamp,v+vec2(t.x,-t.y),scale).rgb+textureLod(stamp,v+vec2(-t.x,t.y),scale).rgb;
       return soft*(1./6.);
     }
     void main(){
       float contact=blur(1.58).r;
       float near=blur(3.34).g;
       float body=blur(4.82).b;
       float wash=blur(6.06).b;
       float shade=1.-exp(-(.92*contact+.58*near+.63*body+.515*wash));
       shade=mix(shade,.985,.58*smoothstep(.46,.961,contact));
       float edge=smoothstep(.0,.13,min(v.x,1.-v.x))*smoothstep(.0,.09,min(v.y,1.-v.y));
       gl_FragColor=vec4(mix(vec3(.065,.058,.094),vec3(.016,.012,.032),low),shade*edge);
     }`})
 const floor=new T.Mesh(new T.PlaneGeometry(4,8),mat)
 floor.rotation.x=-Math.PI/2;floor.position.y=-.0014;floor.renderOrder=-2
 scene.add(floor)
 return {floor,occlusion:mat.uniforms.low}
}
export function background(scene){
 const mat=new T.ShaderMaterial({depthTest:false,depthWrite:false,
    uniforms:{ratio:{value:1},low:{value:0}},vertexShader:`
      varying vec2 at;void main(){at=uv;gl_Position=vec4(position.xy,.99,1.);}`,
    fragmentShader:`
    varying vec2 at;uniform float ratio,low;
    void main(){
      vec2 radial=(at-vec2(.449,.52))*vec2(min(1.57,ratio),1.);
      float v=at.y;
      vec3 top=mix(vec3(.918,.944,.962),vec3(.040,.052,.087),low);
      vec3 wall=mix(vec3(.751,.798,.874),vec3(.149,.197,.277),low);
      vec3 floor=mix(vec3(.909,.929,.960),vec3(.059,.076,.111),low);
      vec3 c=mix(wall,top,smoothstep(.405,.948,v));
      c=mix(c,floor,1.-smoothstep(.085,.457,v));
      float light=exp(-5.*dot(radial,radial));
      c+=mix(vec3(.127,.131,.111),vec3(.104,.083,.098),low)*light;
      c+=vec3(.029,.019,.008)*(1.-smoothstep(.02,.666,at.x));
      c+=(fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))-.5)/255.;
      gl_FragColor=vec4(c,1.);
    }`})
 const q=new T.Mesh(new T.PlaneGeometry(2,2),mat)
 q.frustumCulled=false;q.renderOrder=-1000
 scene.add(q)
 return mat.uniforms
}

export function studioMap(web,mode=1){
 const w=1024,h=512
 const target=new T.WebGLRenderTarget(w,h,{type:T.FloatType,format:T.RGBAFormat,depthBuffer:false})
 const shader=new T.ShaderMaterial({uniforms:{dark:{value:mode}},vertexShader:`varying vec2 at;void main(){at=uv;gl_Position=vec4(position.xy,.1,1.);}`,fragmentShader:`
 varying vec2 at;uniform float dark;
 ${roomShader}
 void main(){
  float t=(at.x-.5)*6.2831853,v=(at.y-.5)*3.14159265;
  vec3 d=vec3(cos(t)*cos(v),sin(v),sin(t)*cos(v));
  vec3 env=room(d,dark);
  env+=softbox(d,vec3(-2.74,6.88,3.72),vec2(.466,.207),.105,vec3(1.98,2.02,2.45));
  env+=softbox(d,vec3(3.,1.9,-3.8),vec2(.613,.224),.158,vec3(1.45,1.54,1.81));
  gl_FragColor=vec4(env,1.);
 }`})
 const quad=new FullScreenQuad(shader),val=new Float32Array(4*w*h)
 web.setRenderTarget(target);quad.render(web);web.readRenderTargetPixels(target,0,0,w,h,val);web.setRenderTarget(null)
 target.dispose();quad.dispose();shader.dispose()
 const map=new T.DataTexture(val,w,h,T.RGBAFormat,T.FloatType,T.EquirectangularReflectionMapping,T.RepeatWrapping,T.ClampToEdgeWrapping,T.LinearFilter,T.LinearFilter)
 map.needsUpdate=true;return map
}
