import assert from 'node:assert/strict'
import {Vector3 as V} from 'three'

export const additions={monza:5793,silverstone:5891,suzuka:5807,spa:7004,abudhabi:5281,bahrain:5412,nordschleife:20832}
export function checkLayout({id,length:len,samples:rows}){
  const xyz=(a,i)=>new V().fromArray(a,i)
  let meters=0,turn=0
  const edges=[]
  for(const [i,a] of rows.entries()){
    const b=rows[(i+1)%rows.length], p=xyz(a,1),q=xyz(b,1),dir=xyz(a,4)
    const d=p.distanceTo(q)
    assert.ok(d>1.97&&d<2.01)
    assert.ok(Math.abs(a[0]-meters)<.012)
    assert.ok(Math.abs(dir.length()-1)<.00002&&Math.abs(a[8])*a[7]<1)
    const l=new V(dir.z,0,-dir.x).normalize()
    edges.push([p.clone().addScaledVector(l,-a[7]),p.clone().addScaledVector(l,a[7])])
    turn+=a[8]*d
    meters+=d
  }
  assert.ok(Math.abs(meters-len)<.01)
  const winding=id==='suzuka'?0:['miami','baku','abudhabi'].includes(id)?1:-1
  assert.ok(Math.abs(turn-winding*2*Math.PI)<.08)
  const crossings=new Set()
  function orient(a,b,c){return (b.x-a.x)*(c.z-a.z)-(b.z-a.z)*(c.x-a.x)}
  const seg=edges.flatMap(([a,b],i)=>[[a,edges[(i+1)%rows.length][0]],[b,edges[(i+1)%rows.length][1]]])
  const tiles=new Map()
  for(const [a,b] of seg){
    for(let x=Math.floor(Math.min(a.x,b.x)/10);x<=Math.floor(Math.max(a.x,b.x)/10);x++){
      for(let z=Math.floor(Math.min(a.z,b.z)/10);z<=Math.floor(Math.max(a.z,b.z)/10);z++){
        const key=x+','+z
        if(!tiles.has(key))tiles.set(key,[])
        const tile=tiles.get(key)
        for(const [c,d] of tile){
          if(orient(a,b,c)*orient(a,b,d)>=0||orient(c,d,a)*orient(c,d,b)>=0)continue
          // 只允许铃鹿两层边线相交。 Only the separated decks at Suzuka may overlap in plan.
          assert.equal(id,'suzuka','crossing edges')
          assert.ok(Math.min(a.y,b.y)-Math.max(c.y,d.y)>10,'bridge clearance')
          crossings.add(a)
        }
        tile.push([a,b])
      }
    }
  }
  assert.equal(crossings.size,id==='suzuka'?4:0)
  if(id in additions)assert.ok(rows.every(r=>Math.abs(r[8])*(r[7]+7.74)<1),'inverted barrier')
  return {meters,edges}
}
