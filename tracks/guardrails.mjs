export const railColors={Guardrail:0xd3dbe1,RailWeb:0x586877,RailPost:0x394655,Reflector:0xffbf38}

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
