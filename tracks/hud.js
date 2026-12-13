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
  return raw==null?null:Math.round((raw+(c.penalty_s||0))*1e6)/1e6
}
export function penaltyLabel(c){
  return c.penalty_s?' (罚+'+c.penalty_s+'s)':''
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

export function standings({cars,names,ranking,rank,focus,progress,gp,atEnd,compoundColor}){
  const board=$('#board'),leader=cars[ranking[0]]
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
    write(cells[0],rank(i))
    write(cells[1],names[i].slice(0,14))
    write(cells[2],gp?c.compound[0]:'')
    cells[2].style.color=compoundColor[c.compound]||''
    write(cells[3],gp?c.age+'圈 · P'+c.stops:'')
    let state
    if(c.flag==='BLACK')state='DSQ'
    else if(c.flag==='RETIRED')state='DNF'
    else if(gp&&atEnd&&!c.classified)state='NC'
    else if(gp&&c.finish&&atEnd){
      const lost=leader.completed-c.completed
      state=lost>0?'+'+lost+' LAP':i===ranking[0]?raceTime(c)?.toFixed(2):'+'+(raceTime(c)-raceTime(leader)).toFixed(2)
    }else if(c.finish)state=raceTime(c).toFixed(3)+'s'
    else if(atEnd)state=gp?'DNF':'DNF '+progress(c).toFixed(1)+' m'
    else state=gp?(c.lane==='TRACK'?'L'+c.lap:c.lane):Math.floor(c.s)+' m'
    write(cells[4],state+penaltyLabel(c))
  })
}

export function marker(ctx,xy,color,radius){
  ctx.beginPath()
  ctx.arc(...xy,radius,0,Math.PI*2)
  ctx.fillStyle=color
  ctx.strokeStyle='#101b22'
  ctx.lineWidth=4
  ctx.stroke()
  ctx.fill()
}
