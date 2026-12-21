import * as T from 'three'

// One periodic rubber height/colour field for the grid. R: longitudinal scuff,
// G: rolled-up grains, B: blister craters with raised lips, A: fine rubber.
function rubberMap(){
  const w=256,h=512,data=new Uint8ClampedArray(w*h*4)
  let seed=12805
  const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296)
  const line=Float32Array.from({length:w},()=>random()-.5)
  for(let x=0;x<w;x++){
    const band=line[x]+.65*(line[(x-1)&(w-1)]+line[(x+1)&(w-1)])
    let streak=0
    for(let y=0;y<h+32;y++){
      streak=.93*streak+.2*(random()-.5)
      if(y<32)continue
      const i=((y-32)*w+x)*4
      data[i]=128+84*band+144*streak+32*(random()-.5)
      data[i+2]=128
      data[i+3]=random()*255
    }
  }
  // Offset each row of a tear in the direction of shear. All brush strokes
  // wrap at both edges, including those spanning the angular seam.
  for(let k=0;k<3200;k++){
    const pit=k<190,x=random()*w,y=random()*h
    const rx=pit?1.5+random()*5:.65+random()**3*2.3
    const ry=pit?rx*(.6+random()):1.3+random()**2*6
    const slope=(random()-.5)*(pit?.5:1.12),strength=.35+.65*random()
    for(let j=Math.floor(y-ry);j<=y+ry;j++){
      const v=(j-y)/ry,c=x+slope*(j-y)
      for(let i=Math.floor(c-rx);i<=c+rx;i++){
        const d=((i-c)/rx)**2+v*v
        if(d>=1)continue
        const p=((j&(h-1))*w+(i&(w-1)))*4
        if(pit)data[p+2]=128+strength*(d<.56?-124:100)*(1-d**4)
        else data[p+1]=Math.max(data[p+1],255*strength*(1-d*d))
      }
    }
  }
  const map=new T.DataTexture(new Uint8Array(data.buffer),w,h)
  map.name='Tread · rubber'
  map.wrapS=map.wrapT=T.RepeatWrapping
  map.generateMipmaps=true
  map.minFilter=T.LinearMipmapLinearFilter
  map.magFilter=T.LinearFilter
  map.needsUpdate=true
  return map
}

let rubber,users=0
const unit=x=>Number.isFinite(x)?T.MathUtils.clamp(x,0,1):0

// Called only when the Arena player changes frame pairs. Its legacy
// telemetry already contains life in percent, even without defect columns.
const zero=Object.freeze([0,0,0,0])
function unpack(n){
  if(n===0)return zero
  return [(n&255)/255,(n>>>8&255)/255,(n>>>16&255)/255,(n>>>24)/255]
}
export function arenaTyres(state,percent){
  if(percent?.length===4)state.tyres={life:percent.map(x=>Number.isFinite(x)?x/100:null)}
  else if(state.life_u8!=null)state.tyres={life:unpack(state.life_u8)}
  for(const key of ['graining','blistering','flat_spot','wheel_water']){
    const value=state[key+'_u8']
    if(value!=null)state[key]=unpack(value)
  }
}

// A replay has the total flat loss, not the two angular moments used by
// the solver. Anchor a representative scar to the first affected sample of
// this set. Rotation is about local +X. Never integrate using display time.
function sameSet(a,b){
  return a.stops===b.stops&&a.release_turn===b.release_turn&&a.compound===b.compound
}
function mark(wheel,read,index,j,car){
  if(wheel.anchor&&sameSet(wheel.anchor,car))return
  let lo=0,hi=index
  while(lo<hi){
    const mid=(lo+hi)>>>1,c=read(mid)
    if(sameSet(c,car)&&c.flat_spot?.[j]>0)hi=mid
    else lo=mid+1
  }
  const angle=read(hi).wheel_angle?.[j]
  wheel.axis.x=Number.isFinite(angle)?-Math.cos(angle):0
  wheel.axis.y=Number.isFinite(angle)?Math.sin(angle):0
  wheel.anchor={stops:car.stops,release_turn:car.release_turn,compound:car.compound}
}

// The stock low mesh and the separate S01 cars have no tread UVs. Use the
// original local coordinates without splitting the GLB seam or changing LODs.
function bindWheel(wheel,j,seat){
  const mesh=wheel?.getObjectByName(wheel.name+'_TYRE')
  if(mesh?.material?.name!=='Soft · slick'||!mesh.material.isMeshStandardMaterial)return
  const original=mesh.material,material=original.clone()
  const wear=new T.Vector4(0,0,0,0),axis=new T.Vector3()
  if(!mesh.geometry.boundingBox)mesh.geometry.computeBoundingBox()
  const {min,max}=mesh.geometry.boundingBox
  const shape=new T.Vector4(2/(max.x-min.x),(seat*.618034+j*.271828)%1,0,0)
  material.customProgramCacheKey=()=>original.customProgramCacheKey()+'-tread-1'
  material.onBeforeCompile=(shader,renderer)=>{
    original.onBeforeCompile(shader,renderer)
    shader.uniforms.treadMap={value:rubber}
    shader.uniforms.treadWear={value:wear}
    shader.uniforms.treadShape={value:shape}
    shader.uniforms.treadAxis={value:axis}
    shader.vertexShader='varying vec4 treadLocal;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>',`#include <begin_vertex>
        float treadRange=length(modelViewMatrix[3].xyz)/projectionMatrix[1][1];
        treadLocal=vec4(position,1.-smoothstep(4.,7.,treadRange));`)
    shader.fragmentShader=treadHeader+shader.fragmentShader
      .replace('#include <roughnessmap_fragment>',treadSurface)
      .replace('#include <normal_fragment_maps>',treadNormals)
  }
  mesh.material=material
  return {mesh,original,material,wear,shape,axis}
}

export function bindTyres(car,seat,palette,read){
  if(palette){
    car.stripes=new T.MeshBasicMaterial()
    for(const wheel of car.parts.wheels){
      for(const mesh of wheel?.children??[]){
        if(mesh.isMesh&&(!mesh.material.name||mesh.material.name.endsWith('sidewall stripe')))mesh.material=car.stripes
      }
    }
  }
  const wheels=car.parts.wheels.map((wheel,j)=>bindWheel(wheel,j,seat))
  const active=wheels.some(Boolean)
  if(active){
    rubber??=rubberMap()
    users++
  }
  // The two outer mesh LODs share the original material. A pit ghost owns
  // its transparent clones until pitGhost restores the opaque set.
  let distant=false
  function detail(level){
    if(!active||car.ghost?.active||distant===(level>=2))return
    distant=level>=2
    for(const w of wheels)if(w)w.mesh.material=distant?w.original:w.material
  }
  function sample(a,b,t,index,rate=0){
    // Keep a complete set until the service frame, even for same-compound stops.
    const c=t>=1?b:a
    if(car.stripes&&palette[c.compound])car.stripes.color.set(palette[c.compound])
    if(!active)return
    if(c!==a){a=b;index++}
    if(!sameSet(a,b)||b.tyres?.distance<a.tyres?.distance)b=a
    const grooves=c.compound==='WET'?2:c.compound==='INTER'?1:0
    for(let j=0;j<4;j++){
      const wheel=wheels[j]
      if(!wheel)continue
      const {wear,shape,axis}=wheel
      const life=a.tyres?.life?.[j]
      const abrasion=Number.isFinite(life)?1-unit(T.MathUtils.lerp(life,b.tyres?.life?.[j]??life,t)):0
      const flat=unit(c.flat_spot?.[j])
      if(flat)mark(wheel,read,index,j,c)
      // Keep the radial streaks at speed, fade rotating high frequencies
      // before they strobe. A pause, scrub or locked wheel restores detail.
      const omega=a.wheel_speed?.[j]??a.v/.36
      const spin=T.MathUtils.lerp(omega,b.wheel_speed?.[j]??omega,t)
      const recorded=Number.isFinite(life)||a.graining||a.blistering||a.flat_spot||a.wheel_water||grooves
      axis.z=recorded?T.MathUtils.smoothstep(Math.abs(spin*rate)||0,3,76):-1
      wear.set(abrasion,between(a.graining,b.graining,j,t),between(a.blistering,b.blistering,j,t),flat)
      shape.z=grooves
      shape.w=between(a.wheel_water,b.wheel_water,j,t)
    }
  }
  function dispose(){
    for(const wheel of wheels)if(wheel){
      wheel.mesh.material=wheel.original
      wheel.material.dispose()
    }
    if(active&&--users===0){rubber.dispose();rubber=null}
    car.tyres=null
  }
  car.tyres={sample,detail,dispose}
}

function between(a,b,j,t){
  const value=unit(a?.[j])
  return T.MathUtils.lerp(value,unit(b?.[j]??value),t)
}

const treadHeader=`
  varying vec4 treadLocal;
  uniform sampler2D treadMap;
  uniform vec4 treadWear;  // spent life, graining, blistering, flat spot
  uniform vec4 treadShape; // inverse half width, phase, compound grooves, water
  uniform vec3 treadAxis; // scar orientation, rotational blur
`

const treadSurface=`
  #include <roughnessmap_fragment>
  float treadHeight=0.;
  if(treadLocal.w>0.&&treadAxis.z>=0.){
    float x=treadLocal.x*treadShape.x;
    float edge=abs(x);
    vec2 radial=normalize(treadLocal.yz);
    float belt=(1.-smoothstep(.74,.94,edge))*treadLocal.w;
    float wear=treadWear.x, grain=treadWear.y, water=treadShape.w;
    // The two sides of atan's cut differ by exactly one turn. Supply
    // continuous gradients to avoid a blurred line at the -pi/pi seam.
    float angle=atan(radial.y,radial.x)*.15915494309+treadShape.y;
    vec2 chart=vec2(.46*x+.5,2.*angle);
    vec2 dx=dFdx(chart),dy=dFdy(chart);
    dx.y-=round(dx.y);
    dy.y-=round(dy.y);
    float blur=treadAxis.z;
    vec4 bed=vec4(0.);
    if(blur<1.)bed=textureGrad(treadMap,chart,dx,dy);
    if(blur>0.){
      float band=textureGrad(treadMap,vec2(chart.x,.5),vec2(dx.x,0.),vec2(dy.x,0.)).r;
      bed=mix(bed,vec4(.5+.58*(band-.5),.14,.502,.5),blur);
    }
    float rough=bed.a-.5, lines=bed.r-.5;
    float scuff=sqrt(wear);
    float shoulder=smoothstep(.45,.78,edge);
    // The smooth, abraded patch interrupts the raised grains. Let streaks
    // run into its edge rather than drawing a stripe around the whole tyre.
    float scar=treadWear.w*(1.-blur)*smoothstep(.958,.979,dot(radial,treadAxis.xy)+.026*lines-.027*x*x);
    float rolls=grain*bed.g*(.4+.9*shoulder)*(1.-scar);
    float pits=treadWear.z*(bed.b-.502);
    float cut=0.;
    if(treadShape.z>0.){
      // Closed circumferential channels and staggered diagonal sipes.
      float wet=step(1.5,treadShape.z);
      float residual=.14+.86*(1.-wear);
      float d=min(abs(edge-.24),abs(edge-.59));
      float w=(.012+.013*wet)*(.6+.4*residual);
      float aa=min(.04,.5*fwidth(x));
      float drains=1.-smoothstep(w-aa,w+aa+.005,d);
      float v=angle*mix(38.,52.,wet)+edge*1.43+.31*step(0.,x);
      float feather=min(.32,.5*(length(vec2(dx.y,dy.y))*26.+fwidth(x)));
      float crossCut=mix(1.-smoothstep(.046-feather,.08+feather,abs(fract(v)-.5)),.126,blur);
      cut=max(drains,crossCut*smoothstep(.49-.39*wet,.54-.39*wet,edge))*residual;
    }
    float tint=1.+.42*wear+(.27+1.9*scuff)*lines+(.06+.43*scuff)*rough
              +.32*shoulder*scuff-1.08*rolls+1.5*pits+scar*(2.35+2.*lines+rough);
    diffuseColor.rgb*=mix(vec3(1.),mix(vec3(1.),vec3(1.04,1.02,.82),scuff)
      *max(.19,tint)*(1.-.72*cut)*(1.-.26*water),belt);
    float r=.48+.23*wear+.32*lines*scuff+.19*rough*scuff+.18*grain+.13*rolls
            +.25*cut-.35*scar-.32*water;
    roughnessFactor=mix(roughnessFactor,clamp(r,.23,.96),belt);
    treadHeight=belt*(scuff*(.00049*lines+.00019*rough)+.00135*rolls
                      +.0026*pits-.0022*cut-.0014*scar);
  }
`

const treadNormals=`
  #include <normal_fragment_maps>
  if(treadLocal.w>0.&&treadAxis.z>=0.){
    vec3 tx=dFdx(-vViewPosition),ty=dFdy(-vViewPosition);
    vec3 sx=cross(ty,normal),sy=cross(normal,tx);
    float det=dot(tx,sx);
    vec3 grad=dFdx(treadHeight)*sx+dFdy(treadHeight)*sy;
    normal=normalize(normal-sign(det)*grad/max(1.e-10,abs(det)));
  }
`
