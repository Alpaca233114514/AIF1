import {personal} from '../liveries.js'
import {teams,autumnTeam} from '../car.js'
import {edition,credit,panelRect} from '../itasha/autumn.js'
import {$,pressed,save,unpack} from './ui.js'

const plain={name:'素车',base:'#adb3bf',dark:'#616674',flash:'#d9dee8',line:'#9498a7'}
const panels=JSON.parse(document.getElementById('arena-panels')?.textContent||'{}')
const community=Object.fromEntries(Object.entries(personal).filter(([key])=>key!=='adachi'&&(panels[key]||document.getElementById('art-'+key))))
const official={claude:teams.claude,gpt:teams.gpt,...teams}
const catalog={...official,...community,[edition]:autumnTeam}
const keys=[...Object.keys(official),...Object.keys(community),edition]
const art=new Map()
async function panel(key){
  if(!Object.hasOwn(panels,key))return null
  const response=await fetch(panels[key])
  if(!response.ok)throw Error('无法加载车衣')
  return response.blob()
}
export const bakedWrap=key=>panels[key+'-atlas']?panel(key+'-atlas'):embedded('wrap-'+key)

export async function artwork(key){
  if(key===edition){
    if(panels.adachi)return panel('adachi')
    if($('#art-cover')||art.has('art-cover'))key='cover'
    else key='adachi'
  }
  return embedded('art-'+key)??panel(key)
}

function embedded(id){
  if(!art.has(id)&&document.getElementById(id)){
    art.set(id,unpack(id).then(bytes=>{
      const first=new Uint8Array(bytes)[0]
      return new Blob([bytes],{type:first===0x89?'image/png':first===0xff?'image/jpeg':'image/webp'})
    }))
  }
  return art.get(id)??null
}

// Vector paint chips share the palette and numbers of the actual atlas.
// They need neither an additional car asset nor a WebGL context per swatch.
function profile(t){
  const {base,dark,flash,line}=t
  const wheel=x=>`<g transform="translate(${x} 34)">
    <circle r="12" fill="#08090b"/><circle r="10" fill="#141517" stroke="#c4443d" stroke-width=".85"/>
    <circle r="7.7" fill="#262932" stroke="#62636b" stroke-width=".65"/>
    <circle r="6" fill="#111218" stroke="#373a3e" stroke-width="1.7" stroke-dasharray="1 1"/>
    <circle r="2.2" fill="#282b32" stroke="#686975" stroke-width=".7"/>
  </g>`
  return `<svg class="profile" viewBox="0 0 182 49" aria-hidden="true">
    <ellipse cx="91" cy="45.5" rx="86" ry="2" fill="#000" opacity=".32"/>
    <path fill="#101115" d="M1 43h22l8-13 19 6 21-6 76-2 21-12 11 16-11 9-25 1H59l-9-2-20-1-6 6H1z"/>
    <path fill="${base}" d="m3 38 14-4 24-9 26-4 7-5h6l7 2 9-10h6l26 12 23 3 13-1 5 8-29 8-69 2-9-4-4-7-13 1-27 8-14 4z"/>
    <path fill="${dark}" d="m57 28 41-5 48 3-17 11-56 3-11-4zM51 28l-35 9 2-2 29-9z"/>
    <path fill="${flash}" d="M46 25 68 21l9-2 12 2 12-12-7 13 15-3 26 6-39-1-13 4zM66 34l16 2 36-6 27-5-11 11-58 4z"/>
    <path fill="${line}" d="m75 35 15-1 49-9-12 4-42 7zM8 38l39-13 11-1-24 6z"/>
    <path fill="#14171c" d="m71 24 11 1-6 6h-7l-3-5zM76 18l4-2 10 2 7-7-3 10H83zM15 40l9-1-3 4H6zM164 29l-3-17 17-2-1 18z"/>
    <path fill="none" stroke="#666972" stroke-width="1.2" d="m71 22-2-5 3-2h11l9 6"/>
    <path fill="none" stroke="#fff" stroke-width=".95" opacity=".63" d="m41 26 29-5 14 1h29l22 3M94 12l5-3 26 11"/>
    <path fill="${base}" d="M1 40l16-4 5 5-1 3H1zm157-29 22-1-2 14-11 2-4-5z"/>
    <path fill="${flash}" d="m162 17 17-6-1 5-14 4zM3 42l17-4v2l-17 4z"/>
    <path fill="#0a0c12" opacity=".32" d="m87 28 33-4 16 2-32 8-24 4z"/>
    <path fill="#0a0b10" d="M143 40H58l5 3h81z"/>
    <text x="110" y="32" fill="${t.ink||'#fff'}" font-size="8" font-weight="900" font-style="italic">${t.no||''}</text>
    ${wheel(39)}${wheel(149)}
  </svg>`
}

export function notify(text){
  const el=$('#message')
  el.textContent=text
  el.hidden=false
  clearTimeout(notify.timer)
  notify.timer=setTimeout(()=>{el.hidden=true},3600)
}

function stepKey(key,delta){
  const at=keys.indexOf(key)
  return keys[at<0?(delta>0?0:keys.length-1):(at+delta+keys.length)%keys.length]
}

export async function connectCollection({vehicle,redraw}){
  const {car,paint,setLivery,snapshot}=vehicle
  const gallery=$('#gallery'),strip=$('#strip'),local=$('#local'),thumb=$('#thumb')
  const body=document.body,controls=['#download','#capture','#panel','#change','#art'].map(q=>$(q))
  const cards=new Map()
  let current=null,wanted=null,serial=0,locked=false,savedCover
  const isAutumn=body.hasAttribute('data-autumn')
  const autumnPanel=!!(panels.adachi||$('#art-adachi'))
  function card(key){
    const team=catalog[key]||plain
    const button=document.createElement('button')
    button.className='skin'
    button.dataset.team=key||'bare'
    button.title=[team.no,team.name].filter(Boolean).join(' · ')
    button.setAttribute('aria-label',button.title)
    button.innerHTML=profile(team)+'<span><strong></strong><b></b></span>'
    $('strong',button).textContent=key===edition?'秋日限定':team.name
    $('b',button).textContent=team.no||''
    button.onclick=()=>{if(gallery.open)gallery.close();choose(key)}
    if(!cards.has(key))cards.set(key,[])
    cards.get(key).push(button)
    return button
  }
  strip.append(...keys.map(card))
  $('#grid').append(...[...keys,null].map(card))
  function reveal(key){
    const button=cards.get(key)?.[0]
    if(!button||button.parentElement!==strip)return
    const x=button.getBoundingClientRect().left-strip.getBoundingClientRect().left
    if(x>=0&&x+button.offsetWidth<=strip.clientWidth)return
    strip.scrollLeft+=x+(button.offsetWidth-strip.clientWidth)/2
  }
  strip.addEventListener('wheel',e=>{
    if(e.ctrlKey||Math.abs(e.deltaX)>Math.abs(e.deltaY))return
    e.preventDefault()
    strip.scrollLeft+=e.deltaY*(e.deltaMode===1?20:1)
  },{passive:false})
  function disable(busy){
    for(const el of controls)el.disabled=busy
    for(const [key,list] of cards)for(const el of list)el.setAttribute('aria-busy',String(busy&&key===wanted))
  }
  function describe(key){
    const t=catalog[key]||plain,autumn=key===edition
    $('#detail-name').textContent=[t.no,t.name].filter(Boolean).join('  ')
    $('#number').textContent=t.no||''
    $('#number').hidden=!t.no
    $('h1').textContent=autumn||key==='quartermaster-race'?t.name:key==='gpt'||key==='astra'?'Astra':t.label||t.name
    $('#variant').textContent=community[key]||autumn&&panels.adachi?'社区车衣 · '+t.credit:autumn?'秋日限定':!key?'原厂车身':key==='gpt'?'白龙':key==='astra'?'绿白':car.userData.numbered?'车队涂装':'插画涂装'
    $('#colors').replaceChildren(...[t.base,t.dark,t.flash,t.line].map(color=>{
      const swatch=document.createElement('i')
      swatch.style.background=color
      return swatch
    }))
    const art=vehicle.originalArt
    $('#art-tools').hidden=!autumn&&!art
    $('#panel').hidden=!autumn
    $('#change').hidden=!autumn||!art
    $('#race').hidden=!autumn||!body.hasAttribute('data-race')
    if(thumb.src)URL.revokeObjectURL(thumb.src)
    thumb.hidden=!art
    if(art){
      thumb.src=$('#original').src=URL.createObjectURL(art.blob)
      $('#portrait small').textContent=art.credit
    }else{
      thumb.removeAttribute('src')
      $('#original').removeAttribute('src')
    }
    $('#art span').textContent=t.layout==='s01'||art?.panel?'查看贴图':art?'查看原画':'选择原画'
    pressed($('#bare'),key===null)
    for(const [id,list] of cards)for(const el of list)pressed(el,id===key)
    reveal(key)
    body.dataset.team=key||'bare'
  }
  async function choose(key,file,initialLoad=false){
    if(locked)return
    const id=++serial
    wanted=key
    disable(true)
    try{
      let custom
      if(key===edition){
        custom=file?{blob:file,credit:'本地原画'}:savedCover
        if(!custom&&autumnPanel)custom={panel:true,credit:personal.adachi.credit+' · '+credit}
        if(!custom&&isAutumn)custom={credit}
      }
      if(!await setLivery(key,custom)||id!==serial)return
      if(key===edition&&file)savedCover=custom
      current=key
      describe(key)
      if(!initialLoad&&window.entryPort){
        if(key&&key!==edition)window.entryPort.postMessage(key)
        else if(key===edition&&panels.adachi&&!savedCover)window.entryPort.postMessage('adachi')
        else notify('仅预览，出战车衣保持不变')
      }
      redraw()
      return true
    }catch(error){
      if(id!==serial)return
      wanted=current
      if(!body.dataset.team)throw error
      notify('无法载入涂装，已保留当前车辆。')
    }finally{if(id===serial)disable(false)}
  }
  function step(delta){choose(stepKey(wanted,delta))}
  $('#prev').onclick=()=>step(-1)
  $('#next').onclick=()=>step(1)
  $('#bare').onclick=()=>choose(null)
  $('#catalog').onclick=()=>{
    gallery.showModal()
    const selected=gallery.querySelector('[aria-pressed=true]')
    selected.focus({preventScroll:true})
    selected.scrollIntoView({block:'nearest'})
  }
  for(const dialog of [gallery,$('#portrait')]){
    $('button',dialog).onclick=()=>dialog.close()
    dialog.addEventListener('click',e=>{
      if(e.target!==dialog)return
      const box=dialog.getBoundingClientRect()
      if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)dialog.close()
    })
  }
  $('#art').onclick=()=>thumb.hidden?local.click():$('#portrait').showModal()
  $('#change').onclick=()=>local.click()
  local.onchange=()=>{
    const file=local.files[0]
    if(file)choose(edition,file)
    local.value=''
  }
  $('#panel').onclick=()=>{
    // A finished panel can be exported again without another lossy encode.
    if(vehicle.originalArt?.panel)return save(vehicle.originalArt.blob,'adachi.webp')
    const c=document.createElement('canvas')
    c.width=panelRect[2];c.height=panelRect[3]
    c.getContext('2d').drawImage(paint.map.image,...panelRect,0,0,c.width,c.height)
    c.toBlob(b=>b?.type==='image/webp'?save(b,'adachi.webp'):notify('当前浏览器无法导出 WebP。'),'image/webp',.97)
  }
  if(body.hasAttribute('data-race')){
    const path=location.protocol==='file:'?'./adachi-race.html':'./race'
    $('#race').href=path+'?driver=adachi&view=orbit&angle=side'
  }
  const stem=()=>current?catalog[current].no+'-'+current:'AIF1-chassis-low'
  $('#download').onclick=async()=>{
    locked=true
    disable(true)
    $('#download span').textContent='导出中…'
    try{
      const data=await snapshot()
      save(new Blob([data],{type:'model/gltf-binary'}),stem()+'.glb')
    }catch(error){console.error(error);notify('导出失败，请重试。')}
    finally{locked=false;disable(false);$('#download span').textContent='导出模型'}
  }
  window.addEventListener('aif1-entry',({detail})=>{
    if(body.dataset.team===(detail.key==='adachi'?edition:detail.key))notify(detail.message)
  })
  const request=new URLSearchParams(location.search).get('livery')??new URLSearchParams(location.hash.slice(1)).get('livery')
  const initial=isAutumn||request==='adachi'?edition:request==='bare'?null:Object.hasOwn(catalog,request)?request:keys[0]
  await choose(initial,null,true)
  return {step,stem,label:()=>catalog[current]?.name||plain.name,reveal:()=>reveal(current)}
}
