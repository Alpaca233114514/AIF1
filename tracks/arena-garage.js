import {teams,personal} from './liveries.js'
import {art} from './art.js'
import {addAero} from './arena-aero.js'

const keys = Object.keys(teams).sort((a,b)=>teams[a].no-teams[b].no)
const custom = Object.keys(personal).filter(key=>art[key])
const catalog = {...teams,...Object.fromEntries(custom.map(key=>[key,personal[key]]))}
const choices = new Map()
const writes = new Map()
const storage = id => 'aif1.livery.'+id
const stored = id => {try {return localStorage.getItem(storage(id))} catch {}}

export function livery(id,key,mine) {
  // 服务器记录优先，本机记录只作补缺。 A pick made on this page beats both.
  if (mine) key = choices.get(id) ?? (Object.hasOwn(catalog,key) ? key : stored(id))
  if (!Object.hasOwn(catalog,key)) {
    const name = String(id).toLowerCase()
    // 按车队分配默认车衣，发车位变化不换色。 Keep the same fallback across grids.
    const index = Array.from(name).reduce((n,c)=>(n*31+c.codePointAt(0))%keys.length,0)
    key = Object.hasOwn(teams,name) ? name : keys[index]
  }
  const baked = Object.hasOwn(teams,key) && !!art[key+'-atlas']
  const src = art[baked?key+'-atlas':key]
  return {...catalog[key],key,baked,src:src && new URL(src,import.meta.url).href}
}

function wheel(x) {
  const ring = (r,color,width,dash='none')=>
    `<circle r="${r}" stroke="${color}" stroke-width="${width}" stroke-dasharray="${dash}" fill="none"/>`
  return `<g transform="translate(${x},263)">
    <circle r="70" fill="url(#tyre)" stroke="#151919" stroke-width="2"/>
    ${ring(68,'#828580',.8)}${ring(65,'#18191a',2)}${ring(63,'#777976',1,'1 5')}
    <path class="tyre-stripes" stroke="#e6e3d5" stroke-width="2.2" fill="none"
      d="M23 -53.25A58 58 0 0 1 54.8 -19M54.8 19A58 58 0 0 1 19 54.8
         M-19 54.8A58 58 0 0 1 -54.8 19M-54.8 -19A58 58 0 0 1 -23 -53.25"/>
    ${ring(53,'#777874',.7)}
    <path id="sidewall${x}" d="M-55 0a55 55 0 0 1 110 0" fill="none" stroke="none"/>
    <text fill="#f5f2e9" font-size="8" letter-spacing="2" font-weight="900" stroke="none">
      <textPath href="#sidewall${x}" startOffset="50%" text-anchor="middle" textLength="26" lengthAdjust="spacingAndGlyphs">AIF1</textPath></text>
    <circle r="46" fill="#161b1c" stroke="#090c0d" stroke-width="2"/>
    ${ring(45,'#a6a9a1',1.7)}${ring(41,'#585e5d',1)}${ring(36,'#717575',.8,'1 4')}
    ${Array.from({length:12},(_,i)=>`<g transform="rotate(${i*30})">
      <path d="M-5 -12L-3 -43H4L2 -35L5 -11Z" fill="url(#alloy)" stroke="#101112" stroke-width=".8"/>
      <path d="M-2 -40L-4 -17M4 -35L5 -26" stroke="#838787" stroke-width=".75"/>
      <circle cy="-30" r="1.2" fill="#adb0aa" stroke="none"/></g>`).join('')}
    <circle r="15" fill="#444747" stroke="#a8a9a0"/>
    ${ring(12,'#161818',2)}${ring(9,'var(--flash)',2)}
    <path d="M-7 0l4 -6h6l4 6 -4 6h-6Z" fill="#a6aaa5" stroke="#0e1415"/>
    <circle r="3.6" fill="#17191a"/>
  </g>`
}

function car(t) {
  const blended = t.src && t.blend
  const shell = 'M42 294Q55 280 112 266L287 219Q369 197 443 197L500 198L539 170L561 126Q568 114 592 121L753 193L862 226L936 237L947 282L828 307L799 319H392L354 286L333 266L290 254L137 287L62 305Z'
  return `<defs>
    ${blended?`<radialGradient id="portrait" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="1" gradientTransform="translate(673 253) scale(${151} 64)">
      <stop offset=".56" stop-color="white"/><stop offset=".76" stop-color="white" stop-opacity=".78"/>
      <stop offset="1" stop-color="white" stop-opacity="0"/>
    </radialGradient>
    <mask id="portrait-mask"><rect x="522" y="183" width="302" height="151" fill="url(#portrait)"/></mask>`:''}
    <linearGradient id="alloy" x2="1" y2=".25"><stop stop-color="#1a2022"/><stop offset=".3" stop-color="#656765"/><stop offset=".55" stop-color="#343939"/><stop offset="1" stop-color="#131617"/></linearGradient>
    <radialGradient id="tyre"><stop offset=".63" stop-color="#101413"/><stop offset=".75" stop-color="#303334"/><stop offset=".92" stop-color="#232526"/><stop offset="1" stop-color="#484a47"/></radialGradient>
    <linearGradient id="shade" x2="0" y2="1"><stop stop-color="#fff" stop-opacity=".25"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".52"/></linearGradient>
    <pattern id="hatch" patternUnits="userSpaceOnUse" width="4" height="4" patternTransform="rotate(32)"><path d="M0 0V4" stroke="#111" stroke-width="1.1"/></pattern>
    <clipPath id="shell"><path d="${shell}"/></clipPath>
    <clipPath id="pod"><path d="M525 205Q590 194 681 202L808 220L825 254L800 299L624 308L580 294L537 260Z"/></clipPath>
  </defs>
  <g fill="none" stroke="currentColor" opacity=".26" stroke-width=".8">
    <path d="M27 334H1094M33 337L1082 333M235 263H975M249 161V346M894 166V346" stroke-dasharray="14 4 2 4"/>
    <path d="M27 332H1090M42 282L403 190M537 94L854 234M555 114H880M974 143L1086 134"/>
    <circle cx="249" cy="263" r="74"/><circle cx="894" cy="263" r="74"/>
  </g>
  <g stroke="#222626" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round">
    <path d="M90 333Q465 313 1004 329L1038 333L902 336H148Z" fill="url(#hatch)" opacity=".45"/>
    <path fill="#252829" d="M776 295L978 258L992 284L1013 293L976 300L965 316L830 324L379 325L357 306L786 305Z"/>
    <path d="M825 241L968 231L999 243L982 247L884 259ZM943 259L988 194L1001 193L982 262Z" fill="url(#alloy)"/>
    <path d="M965 158L986 215L1014 231L1057 204L1071 142Z" fill="var(--dark)"/>
    <path d="M972 153L1019 145L1068 137L1061 172L1031 205Q1007 224 990 202Z" fill="var(--base)"/>
    <path d="M979 162L1064 145L1056 175L1005 209L993 201Z" fill="var(--dark)" stroke="none"/>
    <path d="M990 207L1059 171L1049 187L1017 208L1001 212Z" fill="var(--flash)" stroke="none"/>
    <path d="M967 153L1069 134L1074 140L974 158Z" fill="#232628"/>
    <path d="M974 150L1067 135M993 213L1014 218L1042 201" fill="none" stroke-width=".85"/>
    <text x="1019" y="190" text-anchor="middle" fill="white" stroke="none" font-size="33" font-weight="1000" font-style="italic">${t.no}</text>
    <path d="M420 198L431 156Q472 148 519 164L568 191L555 200Z" fill="#242729"/>
    <path d="M409 196L433 151Q442 145 477 147Q516 150 544 180L542 188Q510 156 477 155L439 158L425 196Z" fill="url(#alloy)"/>
    <path d="M417 191L435 154Q484 138 531 172" stroke="#909290" stroke-width="1" fill="none"/>
    <path d="M447 195L451 120L453 135L455 196M394 204L399 167L401 201" stroke-width="1"/>
    <path d="${shell}" fill="var(--base)"/>
    <g clip-path="url(#shell)" stroke="none">
      <path d="M36 293L401 210L553 201L737 138L589 235L815 322H335L238 259L35 311Z" fill="var(--dark)"/>
      <path d="M34 286L369 216L465 211L544 183L482 222L369 221L39 299Z" fill="var(--flash)"/>
      <path d="M279 255L451 278L652 312L563 327L353 308Z" fill="var(--flash)"/>
      <path d="M363 287L658 315L426 310Z" fill="var(--line)"/>
      <path d="M530 202L604 120L653 128L572 211L745 164L694 215Z" fill="var(--flash)"/>
      <path d="M565 196L710 172L846 221L747 236Z" fill="var(--dark)"/>
      <path d="M581 197L715 181L818 212L752 203Z" fill="var(--line)"/>
      <path d="M325 216L406 202L513 200L484 207Z" fill="#fff" opacity=".75"/>
      <path d="M341 291L501 312L542 326H346ZM719 190L860 212L861 260Z" fill="url(#hatch)" opacity=".75"/>
      ${blended?`<path d="M503 205Q619 169 837 226L821 315H611Q539 284 510 268Z" fill="var(--base)"/>
      <image x="522" y="183" width="302" height="151" mask="url(#portrait-mask)"/>
      <path d="M393 275Q635 344 848 267Q692 343 393 275ZM508 210Q643 168 822 222Q632 179 508 210Z" fill="var(--flash)"/>
      <path d="M465 289Q679 337 833 278M530 202Q655 170 804 216" stroke="var(--line)" stroke-width="1.6" fill="none"/>`:`
      <g clip-path="url(#pod)">
        <path d="M511 193H841V321H511Z" fill="var(--base)"/>
        <path d="M507 315L815 185H845V318Z" fill="var(--dark)"/>
        <path d="M521 320L786 190L807 190L556 320Z" fill="var(--flash)"/>
        ${t.layout==='s01'?'<svg x="522" y="183" width="302" height="151" viewBox="0 0 4096 1280" preserveAspectRatio="none" overflow="hidden"><image width="4096" height="4096"/></svg>':
          t.layout==='lc26'?'<svg x="522" y="183" width="302" height="151" viewBox="1420 376 1420 710" overflow="hidden"><image width="3072" height="3072"/></svg>':
          t.baked?'<svg x="522" y="183" width="302" height="151" viewBox="1420 376 1420 710" overflow="hidden"><image width="3072" height="2048"/></svg>':
          t.src?'<image x="522" y="183" width="302" height="151" preserveAspectRatio="xMidYMid slice"/>':
          `<text x="660" y="277" fill="var(--ink)" stroke="var(--base)" stroke-width="2" paint-order="stroke" font-size="82" font-style="italic" font-weight="900">${t.no}</text>`}
      </g>`}
      <path d="M52 287L381 227L443 216L506 216Q712 169 893 250L947 331H62Z" fill="url(#shade)" opacity=".7"/>
      <path d="M279 241L384 236L414 306L371 295Z" fill="url(#hatch)"/>
    </g>
    <path d="M555 143L563 125Q565 119 578 122L586 127L571 147L553 147Z" fill="#182223"/>
    <path d="M551 152L577 152L595 127L648 151M529 181L559 147M589 194L718 188L801 214M320 220L404 212L446 209" fill="none" stroke-width=".9"/>
    <path d="M492 216Q510 202 551 203L537 225L512 254L493 249Z" fill="#15191b"/>
    <path d="M498 218L541 208L520 220L499 243" fill="url(#alloy)"/>
    <path d="M487 218Q497 197 567 197L552 204L503 213L496 249L479 272Z" fill="var(--base)"/>
    <path d="M463 202L470 186L452 183L447 176L485 176L490 182L477 185L475 204Z" fill="var(--flash)"/>
    <path d="M442 178L483 176L481 181L446 183Z" fill="#25292a"/>
    <path d="M355 273L349 235L362 233L388 307L369 316L353 310Z" fill="url(#alloy)"/>
    <path d="M373 263L390 312L464 314L483 321H380Z" fill="var(--base)"/>
    <path d="M323 245L367 257L367 264L316 253M297 227L350 236L352 242L313 238" fill="url(#alloy)"/>
    <path d="M377 324L798 323L838 310L780 315L442 316L390 307Z" fill="#202427"/>
    <path d="M378 320L800 321M389 317L431 320L622 318" stroke="#b1b2a8" stroke-width="1"/>
    <path d="M404 290Q525 265 554 293T800 297M417 296L464 295M482 302L623 313L771 310L827 281" fill="none" stroke-width="1"/>
    <path d="M751 298L814 266L799 300L755 306Z" fill="url(#hatch)"/>
    <path d="M50 300L159 278L173 291L145 315L197 324L187 329H35L35 324L65 315Z" fill="#222627"/>
    <path d="M46 298L146 277L172 276L146 303L131 321L46 325Z" fill="var(--base)"/>
    <path d="M47 311L167 279L142 303L56 321Z" fill="var(--dark)" stroke="none"/>
    <path d="M46 320L147 299L139 310L45 325Z" fill="var(--flash)" stroke="none"/>
    <path d="M34 326L179 322M39 321L45 289L65 291M128 314L170 309L154 316" fill="none"/>
    <text x="443" y="260" font-weight="1000" font-size="20" font-style="italic" fill="white" stroke="none" text-anchor="middle" textLength="94" lengthAdjust="spacingAndGlyphs">${t.label}</text>
    ${wheel(249)}${wheel(894)}
    <g fill="none" stroke-width=".8" opacity=".76">
      <path d="M181 247Q196 189 257 190M168 291L202 201M841 216Q892 167 947 214M813 269L847 204M352 213L436 193M570 111L741 185M967 148L1082 131"/>
      <path d="M291 322L326 264M934 327L969 265M322 275L371 323M497 295L608 314M958 234L1036 235"/>
    </g>
  </g>`
}

function annotations(design) {
  const value = (part,key,unit='',scale=1)=>{
    const n = design?.[part]?.[key]
    return Number.isFinite(n) ? +(n*scale).toFixed(3)+unit : '—'
  }
  const mm = (part,key)=>value(part,key,' mm',1000)
  const s = design?.suspension, floor = design?.floor
  const balance = s ? '前配重 '+Number(s.front_weight??48)+'% · 重心 '+
    Math.round(250+1000*s.ride_height+Number(s.cg_offset_mm??0))+' mm' : '—'
  const trim = floor ? '扩散器 '+value('floor','diffuser_angle','°')+' · 负荷 '+
    Number(floor.load_pct??100)+'% · '+Number(floor.cp_offset_mm??0)+' mm' : '—'
  const wing = part=>[value(part,'angle','°'),'翼展 '+mm(part,'width')+'　弦长 '+mm(part,'chord')]
  return [
    ['悬挂刚度',value('suspension','stiffness',' N/mm'),'阻尼比 '+value('suspension','damping'),340,237,231],
    ['进气面积',value('cooling','intake_area',' m²'),'散热芯厚度 '+mm('cooling','core_depth'),516,219,435],
    ['动力单元',value('power_unit','power_kw',' kW'),'峰值功率',657,169,704],
    ['尾翼攻角',...wing('rear_wing'),1028,149,978],
    ['前翼攻角',...wing('front_wing'),107,310,154],
    ['离地间隙',mm('suspension','ride_height'),balance,426,326,375],
    ['底板通道',mm('floor','channel_depth'),trim,606,319,679],
    ['增压电机',value('power_unit','boost_kw',' kW'),'增压释放 '+value('power_unit','deploy','%'),787,282,860]
  ]
}

function leader([title,value,details,x,y,bend],i) {
  const left = 36+(i%4)*269
  const top = i<4
  const bar = top ? 83 : 368
  const num = String(i+1).padStart(2,'0')
  return `<g class="callout">
    <path d="M${left} ${bar}H${left+239}" stroke="currentColor" opacity=".35"/>
    <path d="M${x>bend?left:left+239} ${bar}H${bend}L${x} ${y}" stroke="var(--accent)" fill="none" stroke-width="1.55" marker-end="url(#arrow)"/>
    <circle cx="${bend}" cy="${bar}" r="3" fill="var(--accent)"/>
    <g class="wide" transform="translate(${left},${top?42:400})">
      <text font-size="17" font-weight="700"><tspan fill="var(--accent)" font-family="var(--mono)" font-size="15">${num}</tspan>　${title}</text>
      <text x="238" text-anchor="end" font-size="20" font-weight="700" font-family="var(--mono)">${value}</text>
      <text y="27" font-size="15" fill="var(--secondary)">${details}</text>
    </g>
    <g class="compact" transform="translate(${bend},${bar})"><circle r="28" fill="var(--accent)"/>
      <text font-size="35" text-anchor="middle" fill="var(--paper)" font-weight="700" y="12">${i+1}</text></g>
    </g>`
}

const style = `
.rk-garage{overflow:hidden;container:garage / inline-size}
.rk-garage .garage-head,.rk-garage .garage-tools{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:14px 20px}
.rk-garage .garage-head .open-studio{margin-left:auto;white-space:nowrap}
.rk-garage .studio-dialog{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;padding:0;border:0;background:#101114}
.rk-garage .studio-dialog iframe{display:block;width:100%;height:100%;border:0}
.rk-garage .studio-dialog button{position:absolute;left:12px;top:12px;z-index:2}
.rk-garage .garage-head b{font:700 15px var(--mono)}
.rk-garage .garage-head h2{padding-left:10px;border-left:4px solid var(--accent)}
.rk-garage .blueprint{color:var(--ink);background-color:color-mix(in srgb,var(--paper),var(--soft) 34%);
  background-image:radial-gradient(color-mix(in srgb,currentColor 13%,transparent) .65px,transparent .85px);
  background-size:12px 12px;border-block:1px solid var(--line)}
.rk-garage .blueprint svg{display:block;width:100%;height:auto;fill:currentColor;font-family:inherit}
.rk-garage .compact,.rk-garage .part-list{display:none}
.rk-garage .garage-tools{gap:8px 12px}
.rk-garage .livery-picker{display:grid;gap:4px;min-width:0}
.rk-garage .livery-picker small{padding-left:10px;font-size:13px}
.rk-garage .garage-tools select{font-size:14px;font-family:inherit;font-weight:600;background:var(--paper);color:inherit;
  border:1px solid var(--line);border-radius:8px;min-height:37px;min-width:160px;padding:5px 9px}
.rk-garage .garage-tools strong{font-size:14px}
.rk-garage .swatches{display:flex;flex:1;justify-content:flex-end;gap:5px;align-items:center}
.rk-garage .swatches button{flex:1;max-width:27px;min-width:0;min-height:31px;padding:0;display:block;
  border-radius:5px;border:1px solid #8885;background:linear-gradient(128deg,var(--base) 39%,var(--flash) 40% 58%,var(--dark) 59%)}
.rk-garage .swatches button[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:2px}
.rk-garage .swatches button:hover{transform:translateY(-3px)}
.rk-garage .callout:hover path{stroke-width:2.7}
.rk-garage .callout:hover .wide text{fill:var(--accent)}
@container garage (max-width:940px){
  .rk-garage .swatches{flex-basis:100%;justify-content:space-between;padding-block:6px}
}
@container garage (max-width:800px){
  .rk-garage .wide{display:none}
  .rk-garage .compact{display:block}
  .rk-garage .callout path{stroke-width:4}
  .rk-garage .part-list{display:grid;grid-template-columns:1fr 1fr;gap:10px 15px;padding:0 14px 16px;font-size:13px}
  .rk-garage .part-list div{border-top:1px solid var(--line);padding-top:6px}
  .rk-garage .part-list strong{color:var(--accent);margin-right:5px}
  .rk-garage .part-list b{display:block;font:700 16px var(--mono)}
  .rk-garage .part-list span{font-size:12px;color:var(--secondary)}
  .rk-garage .garage-head,.rk-garage .garage-tools{padding:12px 14px;gap:8px}
  .rk-garage .livery-picker{flex:1}
}
@container garage (max-width:630px){
  .rk-garage .swatches{display:grid;grid-template-columns:repeat(13,1fr);gap:9px 5px}
  .rk-garage .swatches button{width:100%;max-width:none}
}
`

async function studioPage(){
  const offline=import.meta.url.startsWith('blob:')
  const template=offline
    ? document.getElementById('aif1-studio').textContent
    : (await import('./garage.js')).default
  const bytes=Uint8Array.from(atob(template),c=>c.charCodeAt(0))
  const panels=offline?art:Object.fromEntries(Object.entries(art).map(([k,v])=>[k,new URL(v,import.meta.url).href]))
  const config='<script id="arena-panels" type="application/json">'+JSON.stringify(panels).replaceAll('<','\\u003c')+'</script>'
  const keys=custom.filter(key=>personal[key].model)
  const urls=offline?null:Object.fromEntries(keys.map(key=>[key,new URL(key+'.glb',import.meta.url).href]))
  const models=offline?keys.map(key=>{
    const node=document.getElementById('aif1-'+key+'.glb').cloneNode(true)
    node.id=key+'.glb'
    return node.outerHTML
  }).join(''):'<script id="arena-models" type="application/json">'+JSON.stringify(urls)+'</script>'
  return new TextDecoder().decode(bytes).replace('<!-- arena-panels -->',()=>config+models)
}

export function drawGarage(slot,{id,version,design,livery:key,saved,saveSetup,saveLivery,signal}) {
  slot.className = ''
  slot.innerHTML = `<style>${style}</style>
    <div class="garage-head"><h2>赛车设定</h2><b></b><small></small></div>
    <div class="blueprint">
      <svg viewBox="0 0 1120 452" role="img" aria-label="AIF1 赛车左视图与部件参数">
        <defs><marker id="arrow" viewBox="0 0 12 10" refX="11" refY="5" markerWidth="8" markerHeight="7" orient="auto">
          <path d="M0 0L12 5L0 10L3 5Z" fill="var(--accent)" stroke="var(--paper)" stroke-width=".6"/></marker></defs>
        <g class="car-body"></g>
        <g class="leaders"></g>
      </svg>
      <div class="part-list"></div>
    </div>
    <div class="garage-tools"><strong>官方车衣</strong>
      <div class="livery-picker"><select aria-label="选择车衣"></select><small hidden></small></div>
      <div class="swatches" role="group" aria-label="车衣配色"></div></div>`
  const header = slot.querySelector('.garage-head')
  header.querySelector('b').textContent = design?.car_name || (design ? 'AIF1' : '暂无设计数据')
  header.querySelector('small').textContent = [version!=null?'v'+version:'','左视图'].filter(Boolean).join(' · ')
  const studio = document.createElement('button')
  studio.className = 'open-studio btn'
  studio.textContent = '进入 3D 车库'
  studio.type = 'button'
  header.append(studio)
  const select = slot.querySelector('select')
  const byline = slot.querySelector('.livery-picker small')
  const swatches = slot.querySelector('.swatches')
  const body = slot.querySelector('.car-body')
  function specs(car) {
    const data = annotations(car)
    slot.querySelector('.leaders').innerHTML=data.map(leader).join('')
    slot.querySelector('.part-list').innerHTML=data.map(([title,value,details],i)=>
      `<div><strong>${i+1}</strong>${title}<b>${value}</b><span>${details}</span></div>`).join('')
    slot.querySelector('svg').setAttribute('aria-label','AIF1 赛车左视图。'+data.map(row=>row.slice(0,3).join(' ')).join('。'))
  }
  specs(design)
  function colors(el,t) {
    for (const part of ['base','dark','flash','line','ink']) el.style.setProperty('--'+part,t[part])
  }
  function choose(next) {
    const t = livery(id,next,false)
    select.value = t.key
    const own = custom.includes(t.key)
    slot.querySelector('.garage-tools strong').textContent = own?'社区车衣':'官方车衣'
    byline.textContent = own?t.credit:''
    byline.hidden = !own
    colors(body,t)
    body.innerHTML = car(t)
    if (t.src) body.querySelector('image').setAttribute('href',t.src)
    for (const swatch of swatches.children) swatch.setAttribute('aria-pressed',swatch.dataset.key===t.key)
  }
  const status=document.createElement('span')
  status.setAttribute('role','status')
  status.hidden=true
  byline.after(status)
  function save(next) {
    const commit=async()=>{
      try {
        if(saveLivery){
          const result=await saveLivery({botId:id,livery:next})
          if(result===false||result?.ok===false)throw Error('车衣保存失败')
        }
        choices.set(id,next)
        let persisted=true
        try {localStorage.setItem(storage(id),next)} catch {persisted=false}
        choose(next)
        status.hidden=persisted||!!saveLivery
        status.textContent='浏览器存储写不进去，刷新后会变回默认车衣。请清理本站数据后重选'
        return saveLivery?'已设为出战车衣':persisted?'已设为本机出战车衣':'仅本次会话生效'
      } catch {
        choose(livery(id,key,true).key)
        status.hidden=false
        return status.textContent='车衣保存失败，请重试'
      }
    }
    // 快速切换时按选择顺序提交。 Serialize writes so the last selection wins.
    const pending=(writes.get(id)??Promise.resolve()).then(commit)
    writes.set(id,pending)
    pending.finally(()=>{if(writes.get(id)===pending)writes.delete(id)})
    return pending
  }
  studio.onclick=async()=>{
    studio.disabled=true
    try{
      const html=await studioPage()
      await writes.get(id)
      if(!slot.isConnected)return
      const dialog=document.createElement('dialog')
      dialog.className='studio-dialog'
      const frame=document.createElement('iframe')
      frame.title='AIF1 3D 车库'
      const close=document.createElement('button')
      close.textContent='‹ 我的 Bot'
      close.onclick=()=>dialog.close()
      const url=URL.createObjectURL(new Blob([html],{type:'text/html'}))
      frame.src=url+'#livery='+encodeURIComponent(select.value)
      const channel=new MessageChannel()
      channel.port1.onmessage=async({data})=>{
        if(!slot.isConnected||typeof data!=='string'||!Object.hasOwn(catalog,data))return
        const message=await save(data)
        channel.port1.postMessage({key:data,message})
      }
      frame.onload=()=>frame.contentWindow.postMessage('aif1-garage','*',[channel.port2])
      const dispose=()=>{
        signal?.removeEventListener('abort',dispose)
        channel.port1.close()
        URL.revokeObjectURL(url)
        dialog.remove()
      }
      dialog.onclose=dispose
      signal?.addEventListener('abort',dispose,{once:true})
      dialog.append(close,frame)
      slot.append(dialog)
      dialog.showModal()
    }catch{status.hidden=false;status.textContent='车库加载失败，请重试'}
    finally{studio.disabled=false}
  }
  const official = document.createElement('optgroup')
  official.label = '官方车衣'
  const communityGroup = document.createElement('optgroup')
  communityGroup.label = '社区车衣'
  select.append(official)
  if (custom.length) select.append(communityGroup)
  for (const name of [...keys,...custom]) {
    const t = catalog[name]
    const label = t.no+' · '+t.name
    ;(custom.includes(name)?communityGroup:official).append(new Option(label,name))
    const swatch = document.createElement('button')
    swatch.type = 'button'
    swatch.dataset.key = name
    swatch.title = label
    swatch.setAttribute('aria-label',label)
    colors(swatch,t)
    swatch.onclick = ()=>save(name)
    swatches.append(swatch)
  }
  select.onchange = ()=>save(select.value)
  choose(livery(id,key,true).key)
  writes.get(id)?.then(()=>{if(slot.isConnected)choose(livery(id,key,true).key)})
  // 服务器还没有记录时，补传以前只存在本机的选择。 Upload a pick made before the host could store it.
  if (saveLivery && !choices.has(id) && !Object.hasOwn(catalog,key) && Object.hasOwn(catalog,stored(id))) save(stored(id))
  addAero(slot,design,{saved,saveSetup,specs})
}
