import {mountDial} from './instruments.js'
import {CanvasTexture,Sprite,SpriteMaterial,SRGBColorSpace,Vector3} from 'three'

const $=s=>document.querySelector(s)
function write(el,value){
  const text=String(value)
  if(el.textContent!==text)el.textContent=text
}
const pad=x=>String(x).padStart(2,'0')
export function initViewerHUD(){
  $('#details').onclick=e=>{
    const on=document.body.classList.toggle('telemetry')
    e.currentTarget.setAttribute('aria-pressed',String(on))
  }
  return mountDial($('#hud'))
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
    const status=ticket.status==='SERVING'?(c.lane==='SERVICE'&&Number.isFinite(pit?.wait)?'停车 '+(pit.wait*.1).toFixed(1)+'s':phase||'服罚中'):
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

export const sectors=['#e05430','#3174c4','#e7a022']

// Use the same longitudinal sample coordinates as the 3D circuit.
export function describeTrack(track,round,total,quality=''){
  $('#round').textContent='ROUND '+pad(round)+' / '+pad(total)+(quality?'  ·  '+quality:'')
  $('h1').textContent=track.cn
  $('article p').textContent=track.name
  $('#stats').innerHTML='<div><b>'+(track.length/1000).toFixed(3)+'</b><em>km</em></div><div><b>'+track.turns.length+'</b><em>弯道</em></div>'
  $('#sectors').innerHTML=track.sectors.map((len,i)=>
    '<div class="row" style="--c:'+sectors[i]+';flex:'+len+'"><b>S'+(i+1)+'</b> '+(len/1000).toFixed(3)+' km</div>').join('')
  const heights=track.samples.map(row=>row[2]),lo=Math.min(...heights),hi=Math.max(...heights)
  const elevation=h=>54-48*(h-lo)/Math.max(.01,hi-lo)
  const line='M'+track.samples.filter((_,i)=>i%5===0).map(r=>
    (260*r[0]/track.length).toFixed(2)+','+elevation(r[2]).toFixed(2)).join('L')+'L260,'+elevation(heights[0])
  $('#terrainArea').setAttribute('d',line+'V60H0Z')
  $('#terrainLine').setAttribute('d',line)
  $('#relief').textContent='高差 '+(hi-lo).toFixed(1)+' m'
  $('#lapDistance').textContent=(track.length/1000).toFixed(3)+' km'
  const cursor=$('#cursor')
  return (s,y)=>cursor.setAttribute('transform','translate('+(260*Math.max(0,Math.min(1,s/track.length)))+' '+elevation(y)+')')
}

export function startingGrid(cars){
  return cars.map(c=>1+cars.filter(other=>other.s>c.s).length)
}

export function mapState(c,gp,atEnd,vsc){
  if(c.flag==='BLACK')return ['黑旗','out']
  if(c.flag==='RETIRED'&&c.reason==='race_time_limit')return ['时间到','out']
  if(c.flag==='BLACK_WHITE'&&c.reason==='slow_driving')return ['慢驶警告','warn']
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

export const compoundColor={SOFT:'#ff5959',MEDIUM:'#ffd44d',HARD:'#f0f5ff',INTER:'#45cf78',WET:'#439aff'}
const tyreName={SOFT:'软胎',MEDIUM:'中性胎',HARD:'硬胎',INTER:'半雨胎',WET:'全雨胎'}

export function mountTyres(redraw){
  const panel=$('#wheels'),hint=document.createElement('small'),faults=document.createElement('small')
  const names=['左前','右前','左后','右后']
  let wheel=-1,state
  panel.append(hint)
  const buttons=names.map((name,j)=>{
    const cell=document.createElement('button')
    cell.innerHTML=name+'<strong></strong><span></span><i></i>'
    cell.title=name+'轮特写 · 再按返回'
    cell.onclick=()=>select(wheel===j?-1:j)
    panel.append(cell)
    return cell
  })
  panel.append(faults)
  function select(j){
    if(wheel===j)return
    wheel=j
    update(state)
    redraw()
  }
  function update(c){
    state=c
    panel.hidden=!(c.tyres?.life||c.graining||c.flat_spot||c.blistering||c.wheel_water)
    if(panel.hidden||wheel>=0&&c.part_damage?.[wheel+2]>=1)wheel=-1
    document.body.classList.toggle('inspecting',wheel>=0)
    if(panel.hidden)return
    const remaining=c.tyres?.life?.[wheel]
    const loss=Number.isFinite(remaining)?' · 磨损 '+(100*(1-remaining)).toFixed(1)+'%':''
    write(hint,wheel<0?(c.tyres?.life?'轮胎余量':'未记录余量')+' · 点按查看胎面':
      names[wheel]+loss+' · 再按返回')
    buttons.forEach((cell,j)=>{
      const life=c.tyres?.life?.[j],temp=c.tyres?.temperature?.[j]
      const pct=Number.isFinite(life)?Math.round(100*life)+'%':''
      cell.disabled=c.part_damage?.[j+2]>=1
      cell.setAttribute('aria-pressed',String(j===wheel))
      write(cell.children[0],cell.disabled?'脱落':pct)
      write(cell.children[1],!cell.disabled&&Number.isFinite(temp)?Math.round(temp)+'°':'')
      cell.lastElementChild.hidden=!pct||cell.disabled
      cell.style.setProperty('--life',pct||'0%')
      cell.style.setProperty('--color',life<.2?'#ff5959':compoundColor[c.compound]||'#fff')
    })
    const fields=[]
    if(wheel>=0){
      for(const [name,values] of [['起粒',c.graining],['起泡',c.blistering],['平斑',c.flat_spot],['积水',c.wheel_water]]){
        const x=values?.[wheel]
        if(x>0)fields.push(name+' '+(x<.005?'<1':Math.round(x*100))+'%')
      }
    }
    write(faults,fields.join(' · '))
    faults.hidden=!fields.length
  }
  $('#details').addEventListener('click',()=>select(-1))
  return {get wheel(){return wheel},update,reset:()=>select(-1)}
}

export function mountStrategy(root){
  root.innerHTML=`
  <div class="metric"><span id="startSlot" title="发车位"><small>GRID</small><strong id="startGrid"></strong></span><small>LAP</small><b id="lap"></b><span id="laps"></span></div>
  <div id="sprintState"></div>
  <div id="laptime"></div>
  <div id="compound"></div>
  <div id="pitinfo"></div>
`
  const el=id=>root.querySelector('#'+id)
  const grid=el('startGrid'),lap=el('lap'),total=el('laps'),status=el('sprintState')
  const time=el('laptime'),compound=el('compound'),info=el('pitinfo')
  return (c,slot,laps,now,limit,gp,atEnd,vsc)=>{
    write(grid,pad(slot))
    write(lap,pad(Math.min(c.lap||1,laps||1)))
    write(total,'/ '+pad(laps||1))
    status.hidden=gp
    for(const field of [time,compound,info])field.hidden=!gp
    if(!gp){
      const [label,tone]=mapState(c,gp,atEnd,vsc)
      write(status,label)
      status.dataset.tone=tone
      return
    }
    const elapsed=c.finish?c.last_lap:Number.isFinite(c.lap_start)?Math.max(0,now-c.lap_start):null
    write(time,elapsed==null?'—':clock(elapsed))
    write(compound,(tyreName[c.compound]||'—')+' · '+(c.age??'—')+' 圈')
    compound.style.color=compoundColor[c.compound]||''
    const state=c.finish?'已冲线':['BLACK','RETIRED'].includes(c.flag)?'已退赛':
      pitStatus(c)||(c.pit?.request?'预约 '+['','软胎','中性胎','硬胎'][c.pit.request]:'赛道上')
    const speed=limit && ['APPROACH','CLEARED','COMMITTED'].includes(c.pit?.phase)?' · '+Math.round(limit*3.6)+' km/h':''
    write(info,'PIT '+(c.stops??0)+'　'+state+speed+'\n上圈 '+(c.last_lap?.toFixed(3)??'—')+'　最佳 '+(c.best_lap?.toFixed(3)??'—'))
  }
}

export function section(t,s){
  return s<t.sectors[0]?0:s<t.sectors[0]+t.sectors[1]?1:2
}
export function drawTrackMap(mini,track,box){
  const c=mini.getContext('2d'),center=box.getCenter(new Vector3()),size=box.getSize(new Vector3())
  const scale=Math.min(385/size.x,247/size.z)
  const toMap=v=>[220+(v.x-center.x)*scale,150+(v.z-center.z)*scale]
  c.clearRect(0,0,440,300)
  c.lineWidth=7;c.lineJoin='round';c.lineCap='round'
  for(let i=0;i<3;i++){
    c.beginPath()
    for(const r of track.samples)if(section(track,r[0])===i)c.lineTo(...toMap(new Vector3(r[1],r[2],r[3])))
    c.strokeStyle='#fff';c.stroke()
  }
  return toMap
}

export function raceOrder(cars,gp,atEnd,length,checkpoints){
  function progress(c){
    if(gp){
      if(atEnd)return (c.completed+1)*10000-raceTime(c)
      const distance=c.ghost&&c.finish?c.completed*length:c.s
      return distance-(c.finish?raceTime(c):0)*.00001
    }
    if(c.finish)return length+301-raceTime(c)
    return atEnd&&checkpoints?(checkpoints[c.passed-1]?.s??0):c.s
  }
  const scores=cars.map(c=>c.flag==='BLACK'||c.flag==='RETIRED'||(gp&&atEnd&&!c.classified)
    ? -Infinity : progress(c))
  const ranking=cars.map((_,i)=>i).sort((i,j)=>scores[j]-scores[i])
  const ranks=[]
  ranking.forEach((i,j)=>{
    const prev=ranking[j-1]
    ranks[i]=scores[i]===-Infinity?null:j&&scores[i]===scores[prev]?ranks[prev]:j+1
  })
  return {ranking,ranks,progress}
}

export function standings({cars,names,carColors,ranking,rank,focus,progress,gp,atEnd,compoundColor}){
  const board=$('#board'),leader=cars[ranking[0]]
  const car=cars[focus]
  write($('#driverName'),names[focus])
  write($('#position'),rank(focus)==null?'—':pad(rank(focus)))
  write($('#field'),'/ '+pad(cars.length))
  if(board.childElementCount!==cars.length){
    board.replaceChildren(...cars.map(()=>{
      const row=document.createElement('div')
      row.tabIndex=0
      row.setAttribute('role','button')
      row.onclick=()=>{
        const select=$('#driver')
        select.selectedIndex=Number(row.dataset.seat)
        select.dispatchEvent(new Event('change'))
      }
      row.onkeydown=e=>{
        if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();row.click()}
      }
      row.innerHTML='<b></b><span></span><i></i><small></small><em></em>'
      return row
    }))
  }
  ranking.forEach((i,j)=>{
    const c=cars[i],row=board.children[j],cells=row.children
    row.classList.toggle('selected',focus===i)
    if(row.ariaPressed!==String(focus===i))row.ariaPressed=String(focus===i)
    if(row.dataset.seat!==String(i)){
      row.dataset.seat=i
      row.title='跟随 '+names[i]
    }
    row.style.setProperty('--car-color',carColors[i])
    write(cells[0],rank(i)??'—')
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
