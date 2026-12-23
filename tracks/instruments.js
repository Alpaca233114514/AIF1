// 旧回放按车速估算。 Estimate only for legacy recordings.
const shiftAt=[105,142,177,211,242,274,310,375]
function sample(kmh,car){
  if(car?.gear===-1)return {gear:"R",level:Math.max(0,Math.min(10,9.2*(car.rpm-3800)/8200))}
  if(Number.isInteger(car?.gear)&&car.gear>=1&&car.gear<=8&&Number.isFinite(car.rpm))
    return {gear:car.gear,level:Math.max(0,Math.min(10,9.2*(car.rpm-3800)/8200))}
  const gear=shiftAt.findIndex(limit=>kmh<limit)
  const index=gear<0?shiftAt.length-1:gear
  return {gear:index+1,level:Math.max(0,Math.min(10,9.2*kmh/shiftAt[index]))}
}

// 用回放时间驱动指针，跳转和倍速播放不依赖上一帧。 Sample replay time without wall-clock lag.
export function displayDrive(kmh,car,next,fraction=0){
  if(!next)return sample(kmh,car)
  const a=sample(Number.isFinite(car?.v)?car.v*3.6:kmh,car)
  const b=sample(Number.isFinite(next.v)?next.v*3.6:kmh,next)
  if(fraction>=1)return b
  return {gear:a.gear,level:a.level+(b.level-a.level)*fraction}
}

const cx=135,cy=116,start=120,step=24
const point=(angle,r)=>{
  const rad=angle*Math.PI/180
  return [cx+r*Math.cos(rad),cy+r*Math.sin(rad)]
}
const arc=(a,b,r)=>'M'+point(a,r)+' A'+r+' '+r+' 0 0 1 '+point(b,r)

// One dial for standalone replays, live driving and the Meow 3D stage.
export function mountDial(root){
  root.classList.add('fm-gauge')
  root.innerHTML=`<style>
.fm-gauge{--energy:#b6e6ff;container:fm-dial / inline-size;pointer-events:none;
  width:var(--dial);height:var(--dial);color:white;text-align:center;
  text-shadow:0 2px 5px #000c,0 0 10px #0009;
  background:radial-gradient(ellipse 50% 50% at 50% 50%,#090c16c9 0%,#080c1599 62%,transparent 100%)}
#dial{width:100%;display:block;fill:none;filter:drop-shadow(0 1px 2px #020713)}
#ticks path{stroke:#ffffffb0;stroke-width:2.8}
#ticks text{fill:#f8f9ff;font:700 11px 'Arial Narrow',Arial,sans-serif;text-anchor:middle}
#ticks .hot path{stroke:#ff2773;stroke-width:3.7}
#ticks .hot text{fill:#ff4b88}
#needle{fill:white;filter:drop-shadow(0 1px 2px #050817)}
#gear{position:absolute;left:54%;top:46.4%;width:18.7%;aspect-ratio:1;transform:translate(-50%,-50%);
  display:grid;place-items:center;border:solid max(1px,.74cqw) #ffffffad;border-radius:50%;
  font:italic 500 14cqw/1 Arial;color:white;box-shadow:0 1px 8px #0004,inset 0 1px 6px #0006;background:#03061052}
#gear b{font-weight:inherit;transform:scaleX(.81);padding-right:.07em}
#speed,#readout small{position:absolute;right:7.2%;transform-origin:100% 50%;white-space:nowrap;color:white}
#speed{top:57.3%;font:italic 800 35cqw/.91 Arial;letter-spacing:-.045em;transform:scaleX(.82);padding-right:.08em}
#readout small{top:50.1%;font:italic 700 7.4cqw/1 Arial;letter-spacing:-.025em;transform:scaleX(.8);color:#f1f3f8}
#energy{position:absolute;inset:82% auto auto 1%;width:39%;text-align:center;line-height:1.2;font-size:4.9cqw}
#energy div{display:inline-flex;align-items:center;white-space:nowrap;gap:.18em;color:var(--energy);font:italic 800 6.2cqw/1.18 Arial}
#energy svg{width:.68em;height:1em;fill:currentColor;filter:drop-shadow(0 1px 3px #0a1221)}
#energy span{display:block;white-space:nowrap;color:white;font-weight:700;letter-spacing:.02em}
@container fm-dial (max-width:205px){
  #energy{left:0;top:83%;width:40%;font-size:max(9px,5cqw)}
  #energy div{font-size:max(10px,6.7cqw)}
  #energy svg{display:none}
  #ticks text{font-size:13px}
}
</style>
  <svg id="dial" viewBox="0 0 250 250" aria-hidden="true">
    <defs>
      <linearGradient id="needleWhite" x1="0" y1="0" x2="0" y2="1">
        <stop stop-color="#fff"/><stop offset=".52" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity=".45"/>
      </linearGradient>
      <mask id="cellMask" maskUnits="userSpaceOnUse" x="0" y="0" width="250" height="250">
        <path id="charge" pathLength="100" stroke="white" stroke-width="12" fill="none"/>
      </mask>
    </defs>
    <g id="ticks"></g>
    <path id="needle" d="M133 17h4l1 42h-6z" style="fill:url(#needleWhite)"/>
    <g id="cells" stroke-dasharray="3.9 1.1" stroke-width="6">
      <path pathLength="100" stroke="#ffffff48"/>
      <path pathLength="100" stroke="var(--energy)" mask="url(#cellMask)"/>
    </g>
  </svg>
  <div id="gear" aria-label="挡位"><b></b></div>
  <div id="readout"><b id="speed"></b><small>KM/H</small></div>
  <div id="energy" hidden>
    <div><svg viewBox="0 0 14 20" aria-hidden="true"><path d="M8 0 0 12h6l-1 8 9-12H8z"/></svg><strong></strong></div>
    <span></span>
  </div>`
  const $=selector=>root.querySelector(selector)
  for(const path of root.querySelectorAll('#charge,#cells path')){
    path.setAttribute('d',arc(120,236,107))
  }
  const svg=name=>document.createElementNS('http://www.w3.org/2000/svg',name)
  for(let i=0;i<=10;i++){
    const angle=start+i*step
    const group=svg('g'),label=svg('text')
    if(i>=9)group.setAttribute('class','hot')
    if(i){
      const segment=svg('path')
      segment.setAttribute('d',arc(angle-step+1.2,angle-1.2,97))
      group.append(segment)
    }
    const [x,y]=point(angle,85)
    label.setAttribute('x',x)
    label.setAttribute('y',y+3.5)
    label.textContent=i
    group.append(label)
    $('#ticks').append(group)
  }
  const digits=$('#speed'),needle=$('#needle'),gear=$('#gear b')
  const energy=$('#energy'),cells=$('#cells'),charge=$('#charge')
  const percent=$('#energy strong'),mode=$('#energy span')
  let previous=-1,priorPower,priorDrive
  return (speed,power,car,next,fraction)=>{
    const drive=displayDrive(speed,car,next,fraction)
    if(speed!==previous||drive.gear!==priorDrive?.gear||drive.level!==priorDrive?.level){
      priorDrive=drive
      digits.textContent=speed
      gear.textContent=drive.gear
      needle.setAttribute('transform','rotate('+(start+90+step*drive.level)+' '+cx+' '+cy+')')
      previous=speed
    }
    if(!power){
      energy.hidden=true
      cells.style.display='none'
      priorPower=null
      return
    }
    if(!priorPower){
      energy.hidden=false
      cells.style.display=''
    }
    if(priorPower?.percent!==power.percent){
      percent.textContent='ERS '+power.percent+'%'
      charge.setAttribute('stroke-dasharray',power.percent+' 100')
    }
    if(priorPower?.color!==power.color)root.style.setProperty('--energy',power.color)
    if(priorPower?.text!==power.text)mode.textContent=power.text
    priorPower=power
  }
}
