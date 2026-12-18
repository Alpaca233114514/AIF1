export const railColors={Guardrail:0xd3dbe1,RailWeb:0x586877,RailPost:0x394655,Reflector:0xffbf38}

// 维修区路面与主赛道分层，坡道上方留空。 Cut open both ramps, keeping T1 on the deck.
export function pitPassage(quad,box,a,b,i,sign,t,road,light){
  const center=f=>{
    const u=Math.max(0,Math.min(1,(f.s-t.crossStart)/(t.crossEnd-t.crossStart)))
    return 13*(2*u**3*(10-15*u+6*u*u)-1)
  }
  const h=f=>t.depth[Math.round(f.s)]??0
  const at=(f,x,y)=>f.pos(center(f)+x,h(f)+y)
  const strip=(key,x,y,z,w)=>quad(key,at(a,x,y),at(b,x,y),at(b,z,w),at(a,z,w))
  const covered=a.s>=t.portal&&a.s<t.open
  if(!covered){
    const inner=f=>f.pos(sign*10.3)
    quad(road,a.pos(sign*a.w),b.pos(sign*b.w),inner(b),inner(a))
    quad('Concrete',inner(a),inner(b),b.pos(sign*10.3,.86),a.pos(sign*10.3,.86))
    quad('White',a.pos(sign*10.1,.86),b.pos(sign*10.1,.86),b.pos(sign*10.3,.86),a.pos(sign*10.3,.86))
  }
  strip(road,-2.7,0,2.7,0)
  for(const d of [-1,1]){
    const x=d*2.7
    const top=f=>at(f,x,covered?4.65:1-h(f))
    quad('Concrete',at(a,x,0),at(b,x,0),top(b),top(a))
    strip('White',d*2.08,.024,d*2.21,.024)
    strip('Aqua',d*2.22,.023,x,.023)
    strip('Aqua',x-d*.025,.64,x-d*.025,.96)
    if(covered){
      strip(light,d*1.65,4.57,d*1.9,4.57)
      if(!(i%4))box(light,a,center(a)+d*2.63,h(a)+1.38,0,.08,.19,.8)
    }
  }
  if(covered){
    strip('Steel',-2.72,4.65,2.72,4.65)
    if(i%5===0)box('Concrete',a,center(a),h(a)+4.43,0,5.4,.2,.29)
  }else if(a.s<t.portal&&b.s>=t.portal||a.s<t.open&&b.s>=t.open){
    box('Concrete',b,center(b),h(b)+4.65,0,5.65,t.drop-4.65,.65)
    box(light,b,center(b),h(b)+4.48,0,5.4,.16,.72)
  }
}

// 维修区外沿接回主墙，入口和出口仅在内侧开口。 Taper the outer barrier back into the circuit wall.
export function pitEdge(quad,box,a,b,sign,index,length,pit,limit,x,theme,road){
  const edge=f=>{
    const s=f.s>length/2?f.s-length:f.s
    const t=Math.max(0,Math.min(1,(s-pit.entry+1)/32,(pit.exit+1-s)/32))
    return f.w+limit+(x+3.2-f.w-limit)*t*t*(3-2*t)
  }
  const l=edge(a),r=edge(b)
  const face=(key,lo,hi,h,y=h)=>quad(key,a.pos(sign*(l-lo),h),b.pos(sign*(r-lo),h),
                                      b.pos(sign*(r-hi),y),a.pos(sign*(l-hi),y))
  quad(road,a.pos(sign*(a.w-.3),-.006),b.pos(sign*(b.w-.3),-.006),
            b.pos(sign*(r+.2),-.006),a.pos(sign*(l+.2),-.006))
  face(theme,.54,.90,.023)
  face('White',.35,.50,.025)
  face('Steel',0,0,-.15,1.15)
  guardrail(quad,box,a,b,sign,l,r,index)
}

// 用相邻断面共用的端点封住接缝。 Share profile endpoints across adjacent spans.
export function guardrail(quad,box,a,b,sign,x0,x1,index,pit=false){
  const at=(f,x,h,d)=>f.pos(sign*(x-d),h)
  const strip=(color,h,d,y,e)=>quad(color,at(a,x0,h,d),at(b,x1,h,d),at(b,x1,y,e),at(a,x0,y,e))
  for(const h of pit?[.18,.48]:[.18,.49,.80]){
    strip('RailWeb',h,.035,h+.075,.15)
    strip('Guardrail',h+.075,.15,h+.22,.15)
    strip('Guardrail',h+.22,.15,h+.30,.035)
  }
  if(index%2===0)box('RailPost',a,sign*(x0-.08),.03,0,.11,pit?.78:1.09,.14)
  if(index%6===0){
    const h=pit?.61:.91
    box('RailPost',a,sign*(x0-.18),h,0,.08,.19,.26)
    box('Reflector',a,sign*(x0-.23),h+.035,0,.04,.12,.18)
  }
}
