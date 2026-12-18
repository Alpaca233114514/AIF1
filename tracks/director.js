import {Vector3,MathUtils} from 'three'
import {motion} from 'motion'
import {BufferTarget,StreamTarget,CanvasSource,Mp4OutputFormat,Output,canEncodeVideo,QUALITY_HIGH} from 'mediabunny'

const $=s=>document.querySelector(s)
const up=new Vector3(0,1,0)
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const filename=id=>'AIF1-'+id+'-'+new Date().toISOString().replace(/[-:.]/g,'')
function download(blob,name){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(blob)
  link.download=name
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}

// 按实际回合插值，兼容长赛稀疏采样和最后一段。 Use turn numbers even for a partial GP interval.
const frameCursor=new WeakMap()
export function frameAt({frames,header},time){
  const tick=time/header.dt,len=frames.length
  let idx=frameCursor.get(frames)??0
  if(idx>=len)idx=len-1
  const threshold=tick+1e-7
  // 顺序播放走 O(1) 游标，跳转回退二分查找。 Fast O(1) cursor for sequential playback, binary search on seek.
  if(frames[idx].turn<=threshold){
    if(idx+1<len&&frames[idx+1].turn<=threshold){
      idx++
      if(idx+1<len&&frames[idx+1].turn<=threshold){
        let hi=len
        while(hi-idx>1){
          const mid=(idx+hi)>>1
          if(frames[mid].turn<=threshold)idx=mid
          else hi=mid
        }
      }
    }
  }else if(idx>0&&frames[idx-1].turn<=threshold){
    idx--
  }else{
    let lo=0,hi=idx
    while(hi-lo>1){
      const mid=(lo+hi)>>1
      if(frames[mid].turn<=threshold)lo=mid
      else hi=mid
    }
    idx=lo
  }
  frameCursor.set(frames,idx)
  const a=frames[idx],b=frames[idx+1]||a,span=b.turn-a.turn||1
  return {idx,a:a.cars,b:b.cars,seconds:span*header.dt,fraction:MathUtils.clamp((tick-a.turn)/span,0,1)}
}

function prepareShot(shot,{replay,track},pose){
  const {a,b,seconds,fraction}=frameAt(replay,(shot.start+shot.end)/2)
  const states=a.map((car,i)=>motion(car,b[i],seconds,fraction))
  const subject=states[shot.seat],anchor=pose(track,subject.s)
  // 整段锁定同一对手，立交处按赛道里程排除上下层误判。 Lock a rival by race distance, not world-space proximity.
  let rival=-1,gap=45
  states.forEach((c,i)=>{
    const d=Math.abs(c.s-subject.s)
    if(i!==shot.seat&&d<gap&&!a[i].finish&&!a[i].ghost&&!['BLACK','RETIRED'].includes(a[i].flag)){
      rival=i;gap=d
    }
  })
  const side=anchor.curve>0?-1:1
  const stand=anchor.p.clone().addScaledVector(anchor.left,side*10).addScaledVector(up,6)
  return {...shot,rival,stand}
}

export function filmView(shot,time,pose,track,point,state,cam,a,b,seconds,fraction){
  const u=(time-shot.start)/(shot.end-shot.start),ease=u*u*(3-2*u)
  const s=state.s
  const forward=pose(track,s+9).p.sub(pose(track,s-11).p).normalize()
  const left=up.clone().cross(forward).normalize()
  const target=point.p.clone().addScaledVector(up,.75)
  let eye=target.clone(),fov=48
  switch(shot.kind){
    case 'pan':
      eye.copy(shot.stand)
      fov=MathUtils.clamp(2*Math.atan(6.5/eye.distanceTo(target))*180/Math.PI,5,64)
      break
    case 'orbit': {
      const angle=(ease-.5)*Math.PI*.94
      eye.addScaledVector(forward,-9*Math.cos(angle)).addScaledVector(left,9*Math.sin(angle))
        .addScaledVector(up,2.4+3*Math.sin(Math.PI*ease))
      fov=41
      break
    }
    case 'fly':
      eye.addScaledVector(forward,-34+22*ease).addScaledVector(up,48-39*ease)
      target.addScaledVector(forward,7-4*ease)
      break
    case 'duel': {
      let gap=0
      if(shot.rival>=0){
        const i=shot.rival,c=motion(a[i],b[i],seconds,fraction)
        const delta=pose(track,c.s,c.left).p.sub(point.p)
        gap=delta.length()
        // 对手拉开距离时平滑收回主车。 Ease back to the subject if the pair separates.
        const weight=1-MathUtils.smoothstep(gap,30,65)
        target.addScaledVector(delta,.5*weight)
        gap*=weight
      }
      eye.copy(target).addScaledVector(forward,-12-gap*.5).addScaledVector(up,9+gap*.65)
      break
    }
    default:
      eye.addScaledVector(forward,-8.2).addScaledVector(up,1.25)
      target.addScaledVector(forward,4)
      fov=51
  }
  cam.fov=fov
  cam.updateProjectionMatrix()
  return [eye,target,s]
}

// 分块写入，避免为整场回放再分配超长字符串。 Compress large arrays without stringifying the entire race.
async function compress(replay,shots){
  const {guide,stints,frames,actions,filming,...meta}=replay
  if(shots.length)meta.filming={version:1,shots}
  const zip=new CompressionStream('gzip'),writer=zip.writable.getWriter()
  const result=new Response(zip.readable).blob()
  const encoder=new TextEncoder()
  const write=s=>writer.write(encoder.encode(s))
  await write(JSON.stringify(meta).slice(0,-1))
  for(const [key,rows] of Object.entries({frames,actions})){
    if(!rows)continue
    await write(',"'+key+'":[')
    for(let i=0;i<rows.length;i+=128){
      await write((i?',':'')+JSON.stringify(rows.slice(i,i+128)).slice(1,-1))
    }
    await write(']')
  }
  await write('}')
  await writer.close()
  return result
}

export function director({live,web,cam,ctrl,pose,view,state,draw,seek,setPlay}){
  const save=$('#exportReplay'),panel=$('#director'),film=$('#film'),note=$('#filmNote')
  const subject=$('#subject'),angle=$('#angle'),start=$('#inTime'),end=$('#outTime')
  const progress=$('#filmProgress')
  let shots=[],busy=false,stop=false,saving=false,loading=true
  const enable=()=>{save.disabled=loading||saving;film.disabled=loading}
  const opened=on=>{panel.hidden=!on;film.setAttribute('aria-expanded',String(on))}
  const current=()=>({seat:+subject.value,kind:angle.value,start:start.valueAsNumber,end:end.valueAsNumber,speed:+$('#tempo').value})
  const valid=s=>s&&Number.isInteger(s.seat)&&s.seat>=0&&s.seat<subject.length&&
    [...angle.options].some(o=>o.value===s.kind)&&[1,.5,.25].includes(s.speed)&&
    Number.isFinite(s.start)&&Number.isFinite(s.end)&&s.start>=0&&s.end>s.start&&s.end<=state().duration+1e-6
  const length=s=>(s.end-s.start)/s.speed
  const stamp=()=>state().now.toFixed(2)
  const refresh=()=>{
    $('#takes').replaceChildren(...shots.map((s,i)=>{
      const li=document.createElement('li'),select=document.createElement('button'),remove=document.createElement('button')
      select.textContent=(i+1)+'  '+[...angle.options].find(o=>o.value===s.kind).text+' · '+subject.options[s.seat].text+'  '+s.start+'–'+s.end+' s'
      select.title=select.textContent+' ×'+s.speed
      select.onclick=()=>{
        subject.value=s.seat;angle.value=s.kind;start.value=s.start;end.value=s.end;$('#tempo').value=s.speed
        setPlay(false);seek(s.start)
      }
      remove.textContent='×';remove.setAttribute('aria-label','移除镜头 '+(i+1))
      remove.onclick=()=>{shots.splice(i,1);refresh()}
      li.append(select,remove)
      return li
    }))
    note.textContent=shots.length?shots.length+' 个镜头 · '+shots.reduce((n,s)=>n+length(s),0).toFixed(2)+' 秒 · 按列表顺序出片':'时间单位为秒。可直接出片，或加入多段镜头。'
  }
  save.onclick=async()=>{
    saving=true;enable()
    const label=save.querySelector('span')
    label.textContent='保存中…'
    try{
      if(live){
        setPlay(false)
        while(state().pending)await sleep(20)
      }
      const {replay}=state(),track=replay.header.track,turn=replay.frames.at(-1).turn
      let blob
      if(live){
        const r=await fetch('/replay',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({track,turn})})
        if(!r.ok)throw Error('replay '+r.status)
        blob=await r.blob()
      }else blob=await compress(replay,!shots.length&&!panel.hidden&&valid(current())?[current()]:shots.slice())
      download(blob,filename(track)+'-T'+turn+'.json.gz')
    }catch(err){
      console.error(err)
      alert(live?'回放导出失败，请检查本地比赛进程和页面是否同步。':'回放导出失败，请检查浏览器和可用内存。')
    }finally{saving=false;enable();label.textContent='导出回放'}
  }
  film.onclick=()=>{
    if(!panel.hidden)return opened(false)
    setPlay(false)
    const {now,duration}=state()
    subject.selectedIndex=$('#driver').selectedIndex
    start.value=(now>=duration?Math.max(0,duration-6):now).toFixed(2)
    end.value=Math.min(duration,+start.value+6).toFixed(2)
    refresh();opened(true)
  }
  $('#closeFilm').onclick=()=>opened(false)
  $('#markIn').onclick=()=>{start.value=stamp()}
  $('#markOut').onclick=()=>{end.value=stamp()}
  $('#appendShot').onclick=()=>{
    if(!valid(current()))return note.textContent='请检查入点、出点和回放时长。'
    shots.push(current());refresh()
  }
  function clean(){
    document.body.classList.toggle('clean')
    document.activeElement.blur()
    seek(state().now)
  }
  $('#cleanView').onclick=clean
  window.addEventListener('keydown',e=>{
    if(live||loading||e.altKey||e.ctrlKey||e.metaKey)return
    if(busy){if(e.key==='Escape')stop=true;return}
    if(e.key==='Escape'&&document.body.classList.contains('clean'))return clean()
    if(e.target.matches('input[type=number]'))return
    if(e.code==='KeyH'&&!e.repeat)clean()
    if(e.code==='Space'&&document.body.classList.contains('clean')){
      e.preventDefault();if(!e.repeat)$('#play').click()
    }
  })
  $('#stopFilm').onclick=()=>stop=true
  $('#preview').onclick=()=>run(false)
  $('#encode').onclick=()=>run(true)

  async function run(encode){
    if(busy)return
    const list=shots.length?shots:[current()]
    if(!list.every(valid))return note.textContent='请检查入点、出点和回放时长。'
    const before=state(),position=ctrl.object.position.clone(),target=ctrl.target.clone(),ratio=web.getPixelRatio()
    const name=filename(before.track.id)+'.mp4'
    const height=encode?+$('#resolution').value:720,width=height*16/9,fps=+$('#fps').value
    const timeline=list.map(s=>prepareShot(s,before,pose))
    const total=timeline.reduce((n,s)=>n+length(s),0)
    const count=Math.max(1,Math.ceil(total*fps-1e-7))
    let output,source,disk
    busy=true;stop=false;setPlay(false)
    progress.hidden=false
    progress.querySelector('span').textContent='准备中…'
    document.body.classList.add('filming')
    $('#stopFilm').focus()
    try{
      // 长片直接写入临时文件，成功后再落盘。 Commit streamed output only after successful finalization.
      if(encode&&total>=60&&window.showSaveFilePicker){
        const handle=await window.showSaveFilePicker({suggestedName:name,types:[{description:'MP4',accept:{'video/mp4':['.mp4']}}]})
        disk=await handle.createWritable()
      }
      view('chase')
      web.setPixelRatio(1);web.setSize(width,height)
      cam.aspect=width/height
      if(encode){
        if(!await canEncodeVideo('avc',{width,height,frameRate:fps,quality:QUALITY_HIGH}))
          throw Error('当前浏览器不支持该 H.264 配置，请改用 Chrome 或降低分辨率。')
        const sink=disk?new StreamTarget(new WritableStream({write:chunk=>disk.write(chunk)}),{chunked:true}):new BufferTarget()
        output=new Output({format:new Mp4OutputFormat({fastStart:false}),target:sink})
        source=new CanvasSource(web.domElement,{codec:'avc',quality:QUALITY_HIGH})
        output.addVideoTrack(source,{frameRate:fps})
        await output.start()
      }
      let offset=0,index=0,last=0
      const begin=performance.now()
      // 输出帧按绝对时间定位，慢机器只影响耗时。 Drive encoding by output time, independent of display cadence.
      for(let i=0;(!encode||i<count)&&!stop;i++){
        const at=encode?i/fps:(performance.now()-begin)/1000
        if(at>=total)break
        while(index+1<timeline.length&&at>=offset+length(timeline[index])-1e-9){
          offset+=length(timeline[index++])
        }
        const shot=timeline[index]
        draw(shot.start+Math.max(0,at-offset)*shot.speed,shot)
        if(encode)await source.add(at,1/fps)
        if(!encode||performance.now()-last>100){
          progress.querySelector('span').textContent=encode?'渲染 '+(i+1)+' / '+count:'预览 '+(index+1)+' / '+timeline.length
          if(encode)await sleep(0)
          else await new Promise(requestAnimationFrame)
          last=performance.now()
        }
      }
      if(stop){note.textContent='已停止';return}
      if(encode){
        await output.finalize()
        if(disk){await disk.close();disk=null}
        else download(new Blob([output.target.buffer],{type:'video/mp4'}),name)
        note.textContent='已生成无声 MP4 · '+count+' 帧'
      }
    }catch(err){
      if(err.name==='AbortError')note.textContent='已取消'
      else{console.error(err);note.textContent='拍摄失败 · '+err.message}
    }finally{
      if(output?.state==='started')await output.cancel().catch(console.error)
      if(disk)await disk.abort().catch(console.error)
      document.body.classList.remove('filming')
      progress.hidden=true
      web.setPixelRatio(ratio)
      seek(before.now);view(before.mode)
      if(!['map','chase'].includes(before.mode)){
        ctrl.target.copy(target)
        ctrl.object.position.copy(position)
        ctrl.update()
      }
      busy=false
    }
  }

  return {
    get busy(){return busy},
    loading(){loading=true;enable();opened(false)},
    ready(){
      const {replay}=state()
      subject.replaceChildren(...replay.names.map((name,i)=>new Option(name,i)))
      const saved=replay.filming
      shots=saved?.version===1&&Array.isArray(saved.shots)?saved.shots.filter(valid):[]
      loading=false;enable()
    }
  }
}
