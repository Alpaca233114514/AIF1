import {Color} from 'three'
import {paintAtlas,finishSill} from './paint.js'

const numbers='03 06 07 16 21 32 42 09 11 18 23 27 31 36 44 51 55 63 68 77 81 99'.split(' ')
const paints=new Map()

export function applyNumber(car,name,seat,base,atlas){
  car.traverse(mesh=>{
    if(mesh.material?.name!=='AIF1_Wrap')return
    if(!paints.has(seat)){
      const m=mesh.material.clone()
      const dark=new Color(base).multiplyScalar(.065).getStyle()
      const ink=new Color(base).getHSL({}).l>.35?'#10141b':'#ffffff'
      const flash=['#ffffff','#ffe267','#ff6241','#29fbe8'][seat%4]
      m.map=paintAtlas({numbered:true,base,dark,flash,line:'#f7fbff',ink,
        no:numbers[seat],label:name.split(' ')[0].toUpperCase()},null,.5)
      m.color.set(0xffffff)
      atlas.receive(m)
      finishSill(m)
      paints.set(seat,m)
    }
    mesh.material=paints.get(seat)
  })
}

export function startTime(params,duration){
  const seconds=Number(params.get('at'))
  return Number.isFinite(seconds)?Math.max(0,Math.min(seconds,duration)):0
}
