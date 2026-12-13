import assert from 'node:assert/strict'
import {readFile,writeFile,mkdir} from 'node:fs/promises'
import {gunzipSync} from 'node:zlib'
import {Vector3 as V} from 'three'

const html=await readFile(process.argv[2]||'circuit-hd/AIF1-Circuits.html','utf8')
const unpack=key=>{
  const tag='id="pkg-'+key+'">'
  const start=html.indexOf(tag)
  assert.ok(start>=0)
  return gunzipSync(Buffer.from(html.slice(start+tag.length,html.indexOf('</script>',start)),'base64'))
}
const output=process.argv[3]
if(output)await mkdir(output,{recursive:true})
const lengths={shanghai:5451,monaco:3337,barcelona:4657,miami:5412,baku:6003}
const xyz=(a,i=0)=>new V().fromArray(a,i)
for(const [id,len] of Object.entries(lengths)){
  const t=JSON.parse(await readFile((id==='baku'?'circuit-hd/baku/':'tracks/')+id+'.json')), rows=t.samples
  assert.deepEqual(JSON.parse(unpack(id+'.json')),t)
  const glb=unpack(id)
  assert.equal(glb.readUInt32LE(8),glb.length)
  const bin=28+glb.readUInt32LE(12)
  const doc=JSON.parse(glb.toString('utf8',20,bin-8))
  assert.equal(doc.extras.length,len)
  assert.deepEqual(doc.extras.checkpoints,t.checkpoints)
  assert.ok(doc.meshes.some(m=>m.name==='Checkpoint'))
  const uhd=html.includes('data-quality="uhd"')
  const rails=doc.meshes.filter(m=>doc.materials[m.primitives[0].material].name==='Guardrail')
  if(uhd||process.argv[2]?.includes('Racing')||rails.length){
    const count=rails.reduce((n,m)=>n+doc.accessors[m.primitives[0].attributes.POSITION].count,0)
    assert.ok(count>=rows.length*2*3*2*4)
  }
  if(uhd){
    assert.equal(doc.asset.generator,'AIF1 Circuit UHD')
    assert.ok(rails.length>1)
    for(const key of ['tarmac','kerb',id==='miami'?'frond':'canopy'])assert.ok(doc.images.some(img=>img.name===key),key)
    assert.equal(doc.bufferViews.filter(v=>v.target===34963).length,1)
  }
  assert.equal(t.checkpoints.length,t.turns.length*3)
  assert.equal(t.sectors.reduce((a,b)=>a+b),len)
  assert.equal(t.length,len)
  assert.equal(t.grid.length,22)
  if(id==='baku'){
    assert.deepEqual(t.sectors,[2033,2025,1945])
    assert.equal(t.checkpoints.length,60)
    assert.equal(Math.min(...rows.map(r=>r[7]))*2,7.6)
    const [eight,nine,ten]=t.turns.slice(7,10).map(s=>rows[Math.round(s*rows.length/len)])
    assert.ok(eight[8]>.07&&nine[8]<-.04&&ten[2]>eight[2]+2.5)
    assert.ok(doc.meshes.some(m=>m.name==='Limestone'))
  }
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
  assert.ok(Math.abs(turn-(['miami','baku'].includes(id)?1:-1)*2*Math.PI)<.08)
  function orient(a,b,c){return (b.x-a.x)*(c.z-a.z)-(b.z-a.z)*(c.x-a.x)}
  const seg=edges.flatMap(([a,b],i)=>[[a,edges[(i+1)%rows.length][0]],[b,edges[(i+1)%rows.length][1]]])
  const tiles=new Map()
  for(const [a,b] of seg){
    for(let x=Math.floor(Math.min(a.x,b.x)/10);x<=Math.floor(Math.max(a.x,b.x)/10);x++){
      for(let z=Math.floor(Math.min(a.z,b.z)/10);z<=Math.floor(Math.max(a.z,b.z)/10);z++){
        const key=x+','+z
        if(!tiles.has(key))tiles.set(key,[])
        const tile=tiles.get(key)
        for(const [c,d] of tile)assert.ok(orient(a,b,c)*orient(a,b,d)>=0||orient(c,d,a)*orient(c,d,b)>=0,'crossing edges')
        tile.push([a,b])
      }
    }
  }
  for(const mesh of doc.meshes){
    const attr=mesh.primitives[0].attributes
    const mat=doc.materials[mesh.primitives[0].material]
    if(uhd){
      const index=doc.accessors[mesh.primitives[0].indices],view=doc.bufferViews[index.bufferView]
      const count=doc.accessors[attr.POSITION].count
      assert.equal(index.count,count*1.5)
      assert.ok(index.count*4<=view.byteLength)
      assert.equal(glb.readUInt32LE(bin+view.byteOffset+(index.count-1)*4),count-1)
    }
    if(mat.pbrMetallicRoughness.baseColorTexture){
      assert.equal(doc.accessors[attr.TEXCOORD_0].count,doc.accessors[attr.POSITION].count)
    }
    const view=doc.bufferViews[doc.accessors[attr.POSITION].bufferView]
    const p=new Float32Array(glb.buffer,glb.byteOffset+bin+view.byteOffset,view.byteLength/4)
    assert.ok(p.every(Number.isFinite))
    if(mesh.name==='Asphalt'){
      assert.equal(p.length,rows.length*12)
      for(let j=0;j<rows.length;j++){
        const [a,b]=edges[j]
        assert.ok(xyz(p,j*12).distanceTo(a)<.001&&xyz(p,j*12+9).distanceTo(b)<.001)
        assert.ok(xyz(p,j*12+3).distanceTo(edges[(j+1)%rows.length][0])<.001)
        assert.ok(xyz(p,j*12+6).distanceTo(edges[(j+1)%rows.length][1])<.001)
      }
    }
  }
  if(output)await writeFile(output+'/'+id+'.glb',glb,{flag:'wx'})
  console.log(id,meters.toFixed(3),'m / GLB edges match JSON')
}
