import {CanvasTexture,Sprite,SpriteMaterial,SRGBColorSpace,Vector3} from 'three'

const $=s=>document.querySelector(s)
function write(el,value){
  const text=String(value)
  if(el.textContent!==text)el.textContent=text
}
const pad=x=>String(x).padStart(2,'0')
const point=(angle,r)=>{
  const rad=angle*Math.PI/180
  return [120+r*Math.cos(rad),120+r*Math.sin(rad)]
}
const start=145,sweep=250
if(typeof document!=='undefined'){
  for(const arc of document.querySelectorAll('#dial .track,#dial .fill')){
    arc.setAttribute('d','M'+point(start,106)+' A106 106 0 1 1 '+point(start+sweep,106))
  }
  for(let i=0;i<=40;i++){
    const angle=start+sweep*i/40
    const tick=document.createElementNS('http://www.w3.org/2000/svg','path')
    tick.setAttribute('d','M'+point(angle,99)+' L'+point(angle,i%5?95:88))
    $('#ticks').append(tick)
    if(i%10===0){
      const label=document.createElementNS(tick.namespaceURI,'text')
      const [x,y]=point(angle,76)
      label.setAttribute('x',x)
      label.setAttribute('y',y+4)
      label.textContent=i*10
      $('#ticks').append(label)
    }
  }
  $('#details').onclick=e=>{
    const on=document.body.classList.toggle('telemetry')
    e.currentTarget.setAttribute('aria-pressed',String(on))
  }
}

export function speedometer(speed){
  const value=Math.min(400,Math.max(0,speed))
  $('#speed').textContent=speed
  $('#dial .fill').style.strokeDasharray=value+' 400'
  $('#needle').setAttribute('transform','rotate('+(start+90+sweep*value/400)+' 120 120)')
}

export function clock(seconds){
  const tenths=Math.round(seconds*10)
  return Math.floor(tenths/600)+':'+pad(Math.floor(tenths/10)%60)+'.'+tenths%10
}

export function raceTime(c){
  const raw=c.classified?c.lap_start:c.finish
  return raw==null?null:Math.round((raw+(c.penalty_s||0)+(c.finish_adjustment_s||0))*1e6)/1e6
}
export function penaltyLabel(c){
  const seconds=(c.penalty_s||0)+(c.finish_adjustment_s||0)
  return seconds?' (罚+'+seconds+'s)':''
}
export function pitStatus(c,compact=false){
  const pit=c.pit
  const ticket=c.pending_penalties?.find(t=>t.type!=='TIME')
  const phase=({APPROACH:'准备进站',CLEARED:'准予进站',COMMITTED:'已承诺 · 自行制动',
    HOLD:'等待放行',EXIT_LANE:'出站通道',MERGING:'观察车流 · 安全汇入'})[pit?.phase]
  const denial=({WRONG_SIDE:'未靠边',UNSTABLE:'车身不稳',TOO_LATE:'申请过晚',OCCUPIED:'通道被占',OUTSIDE_ENTRY:'偏离入口'})[pit?.denial]
  if(ticket){
    const type=ticket.type==='DRIVE_THROUGH'?'DT':'SG'
    const count=ticket.crossings_remaining
    const status=ticket.status==='SERVING'?(c.lane==='SERVICE'?'停车 '+(pit.wait*.1).toFixed(1)+'s':phase||'服罚中'):
      ticket.status==='COMMITTED'?'已锁定':count?'还可从主赛道过线 '+count+' 次':'须在下次有效过线前进站'
    const reason=({pit_speed:'超速',unsafe_pit_crossing:'危险横切',vsc_pass:'VSC 超车',yellow_pass:'黄旗超车',track_limits:'越界'})[ticket.reason]
    return compact?type+' #'+ticket.id:type+' #'+ticket.id+' '+(reason||'')+' · '+status+(denial?' · '+denial:'')
  }
  if(denial)return '拒绝进站 · '+denial
  if(phase)return phase
  if(c.lane==='SERVICE'){
    if(pit?.serving>0){
      const left=(pit.serving*.1).toFixed(1)+'s'
      const cause=c.reason==='pit_speed'&&c.strikes===1?'维修区超速 · ':''
      return compact?'停罚 '+left:cause+'停罚剩 '+left+'，随后换胎'
    }
    return '换胎'+(Number.isFinite(pit?.wait)?' '+(pit.wait*.1).toFixed(1)+'s':'')
  }
  if(c.lane==='IN'||c.lane==='OUT'){
    const lane=c.lane==='IN'?'进站':'出站'
    if(!c.penalty_s)return lane
    return lane+(compact?' +':' · 待罚 ')+c.penalty_s+'s'
  }
  return ''
}
export function resultLabel(c,gp){
  if(c.flag==='BLACK')return 'DSQ'
  if(c.flag==='RETIRED')return 'DNF'
  if(gp&&!c.classified)return 'NC · 未分类'
  if(!c.finish)return c.classified?'已分类 · '+c.completed+' 圈':'DNF'
  return raceTime(c).toFixed(3)+' s'+penaltyLabel(c)
}

export function liveResults(replay,score){
  const cars=replay.frames.at(-1).cars
  const order=score.map((_,i)=>i).sort((a,b)=>score[b]-score[a])
  const rows=order.slice(0,4).map(i=>replay.names[i]+' '+resultLabel(cars[i],!!replay.header.mode))
  return '完赛顺序　'+rows.join('　')
}

export function startingGrid(cars){
  return cars.map(c=>1+cars.filter(other=>other.s>c.s).length)
}

export function mapState(c,gp,atEnd,vsc){
  if(c.flag==='BLACK')return ['黑旗','out']
  if(c.flag==='RETIRED')return ['退赛','out']
  if(gp&&atEnd&&!c.classified)return ['未分类','out']
  if(c.finish)return ['完赛','done']
  if(atEnd)return ['未完赛','out']
  if(c.lane==='SERVICE')return [c.pit?.serving>0?'停罚':'换胎','warn']
  if(c.pit?.phase==='HOLD')return ['待放行','warn']
  if(c.lane==='OUT'||['MERGING','EXIT_LANE'].includes(c.pit?.phase))return ['出站','warn']
  if(c.lane==='IN'||['APPROACH','CLEARED','COMMITTED'].includes(c.pit?.phase))return ['进站','warn']
  if(vsc)return ['VSC','warn']
  if(c.race_flag==='DOUBLE_YELLOW')return ['双黄旗','warn']
  if(c.race_flag==='YELLOW')return ['黄旗','warn']
  return ['赛道上','green']
}

export function standings({cars,names,carColors,ranking,rank,focus,progress,gp,atEnd,compoundColor,grid,laps,vsc}){
  const board=$('#board'),leader=cars[ranking[0]]
  const car=cars[focus],state=$('#mapState'),[label,tone]=mapState(car,gp,atEnd,vsc)
  write($('#mapLap'),Math.min(car.lap||1,laps||1))
  write($('#mapTotal'),'/'+(laps||1))
  write($('#mapGrid'),grid[focus])
  write(state,label)
  if(state.dataset.tone!==tone)state.dataset.tone=tone
  $('#position').textContent=pad(rank(focus))
  $('#field').textContent='/ '+pad(cars.length)
  if(board.childElementCount!==cars.length){
    board.replaceChildren(...cars.map(()=>{
      const row=document.createElement('div')
      row.innerHTML='<b></b><span></span><i></i><small></small><em></em>'
      return row
    }))
  }
  ranking.forEach((i,j)=>{
    const c=cars[i],row=board.children[j],cells=row.children
    row.classList.toggle('selected',focus===i)
    row.style.setProperty('--car-color',carColors[i])
    write(cells[0],rank(i))
    write(cells[1],names[i].slice(0,14))
    write(cells[2],gp?c.compound[0]:'')
    cells[2].style.color=compoundColor[c.compound]||''
    write(cells[3],gp?c.age+'圈 · PIT '+c.stops:'')
    let state
    if(c.flag==='BLACK')state='DSQ'
    else if(c.flag==='RETIRED')state='DNF'
    else if(gp&&atEnd&&!c.classified)state='NC'
    else if(gp&&c.finish&&atEnd){
      const lost=leader.completed-c.completed
      state=lost>0?'+'+lost+' LAP':i===ranking[0]?raceTime(c)?.toFixed(2):'+'+(raceTime(c)-raceTime(leader)).toFixed(2)
    }else if(c.finish)state=raceTime(c).toFixed(3)+'s'
    else if(atEnd)state=gp?'DNF':'DNF '+progress(c).toFixed(1)+' m'
    else if(gp&&pitStatus(c,true)){
      write(cells[4],pitStatus(c,true))
      return
    }else state=gp?'L'+c.lap:Math.floor(c.s)+' m'
    write(cells[4],state+penaltyLabel(c))
  })
}

// Assign colours once per grid. The same field keeps its colours across
// qualifying, shuffled starts and overtakes, even with duplicate names.
const palette=[
  '#24e6c1','#ff575d','#4cafff','#c28aff','#ff963c','#dcf551',
  '#ff78c8','#54df65','#6984ff','#ffda65','#57ecff','#f55790',
  '#b1ef99','#ffad99','#999aff','#00b79e','#ffb4e8','#87cefa',
  '#cf7aff','#df874f','#c4cfdb','#9fd451'
]
export function gridColors(names){
  const order=names.map((_,i)=>i).sort((a,b)=>names[a]<names[b]?-1:names[a]>names[b]?1:a-b)
  const colors=[]
  order.forEach((seat,j)=>{colors[seat]=palette[j]})
  return colors
}

// Every disc is 22 map pixels across. The transparent padding lets the
// heading arrow rotate about the car's exact location without moving it.
const iconSize=272,discSize=96,mapSize=22*iconSize/discSize
const nose=new Vector3(),origin=new Vector3()
function icon(color,selected){
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=iconSize
  const ctx=canvas.getContext('2d')
  ctx.translate(iconSize/2,iconSize/2)
  function disc(radius,fill){
    ctx.beginPath()
    ctx.arc(0,0,radius,0,Math.PI*2)
    ctx.fillStyle=fill
    ctx.fill()
  }
  disc(discSize/2,'#07131e')
  if(selected){
    disc(43,'#fff')
    ctx.beginPath()
    ctx.moveTo(125,0)
    ctx.lineTo(49,-45)
    ctx.lineTo(64,0)
    ctx.lineTo(49,45)
    ctx.closePath()
    ctx.fillStyle='#fff'
    ctx.fill()
    ctx.lineJoin='round'
    ctx.lineWidth=11
    ctx.strokeStyle='#07131e'
    ctx.stroke()
  }
  disc(34,color)
  return canvas
}

// Share the exact same artwork between the WebGL overview and the HUD.
export function mapDot(color){
  const texture=new CanvasTexture(icon(color,false))
  texture.colorSpace=SRGBColorSpace
  const dot=new Sprite(new SpriteMaterial({map:texture,depthTest:false,depthWrite:false,toneMapped:false}))
  dot.userData={color,selected:false}
  return dot
}

export function selectDot(dot,selected,distance,car,camera){
  if(dot.userData.selected!==selected){
    dot.userData.selected=selected
    dot.material.map.image=icon(dot.userData.color,selected)
    dot.material.map.needsUpdate=true
  }
  dot.scale.setScalar(distance*.009*iconSize/discSize)
  if(selected){
    // Local +Z is the nose after place() applies yaw. The minimap is
    // north-up; the overview must account for the actual camera as well.
    nose.set(0,0,1).applyQuaternion(car.quaternion)
    dot.userData.heading=Math.atan2(nose.z,nose.x)
    if(dot.visible){
      origin.copy(dot.position).project(camera)
      nose.add(dot.position).project(camera).sub(origin)
      dot.material.rotation=Math.atan2(nose.y,nose.x)
    }
  }else dot.material.rotation=0
  dot.renderOrder=selected?40:6
}

export function drawMinimap(ctx,mini,toMap,vehicles,dots,focus,gate){
  const {width,height}=mini
  ctx.clearRect(0,0,width,height)
  ctx.drawImage(mini,0,0)
  if(gate){
    const [x,y]=toMap(gate)
    ctx.beginPath()
    ctx.moveTo(x,y-10);ctx.lineTo(x+10,y);ctx.lineTo(x,y+10);ctx.lineTo(x-10,y)
    ctx.closePath()
    ctx.lineWidth=4;ctx.strokeStyle='#101b22';ctx.stroke()
    ctx.fillStyle='#ffcd60';ctx.fill()
  }
  // Keep overlaps at the real coordinates and paint the focus last.
  const half=mapSize/2
  for(const [i,dot] of dots.entries()){
    if(i===focus||!vehicles[i].visible)continue
    const [x,y]=toMap(dot.position)
    ctx.drawImage(dot.material.map.image,x-half,y-half,mapSize,mapSize)
  }
  const dot=dots[focus]
  ctx.save()
  ctx.translate(...toMap(dot.position))
  ctx.rotate(dot.userData.heading)
  ctx.drawImage(dot.material.map.image,-half,-half,mapSize,mapSize)
  ctx.restore()
}
