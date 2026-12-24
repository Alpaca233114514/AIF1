function mountDemo({tracks,races}) {
  const root = document.querySelector('aif1-arena').shadowRoot
  const observer = new MutationObserver(attach)
  observer.observe(root,{childList:true,subtree:true})
  attach()

  function attach() {
    const slot = root.querySelector('.rk-garage .garage-head')?.parentElement
    const menu = slot?.querySelector('.garage-head .rk-seg')
    if (!menu || slot.querySelector('.eng')) return
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = '数据分析'
    const panel = document.createElement('div')
    panel.className = 'eng'
    const bp = slot.querySelector('.blueprint')
    const tools = slot.querySelector('.garage-tools')
    const label = slot.querySelector('.garage-head small')
    const original = label.textContent
    function toggle(on) {
      panel.hidden = !on
      bp.style.display = tools.style.display = on?'none':''
      label.textContent = on?'v9 · 排位赛':original
      button.setAttribute('aria-pressed',String(on))
      if (on) for (const tab of menu.children) if (tab!==button) tab.setAttribute('aria-pressed','false')
    }
    for (const tab of menu.children) tab.addEventListener('click',()=>toggle(false))
    menu.append(button)
    button.onclick = ()=>toggle(true)
    bp.after(panel)
    toggle(true)
    render(panel)
    slot.style.scrollMarginTop = '86px'
    requestAnimationFrame(()=>slot.scrollIntoView({block:'start'}))
  }

  function render(panel) {
    const plus = v=>Math.abs(v)<.005?'0.00':(v>0?'+':'')+v.toFixed(2)
    const clock = t=>Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0')
    const avg = key=>(races.reduce((sum,r)=>sum+r[key],0)/races.length).toFixed(2)
    const cards = [['参赛场次',races.length],['平均发车位',avg('grid')],['平均最终名次',avg('place')],
      ['完赛率',(100*races.filter(r=>r.status==='完赛').length/races.length).toFixed(1)+'%'],
      ['累计罚时',races.reduce((sum,r)=>sum+r.penalty_sec,0)+' s']]
    panel.innerHTML = `<style>
      .eng{--good:light-dark(#087661,#61d3b3);--bad:light-dark(#bc3821,#ff7966);--hot:var(--accent);font-size:14px;line-height:1.5;border-top:1px solid var(--line)}
      .eng .stats,.eng .plots,.eng .bar,.eng .legend,.eng .detail{display:flex;align-items:center}
      .eng .stats{padding:19px 0;background:color-mix(in srgb,var(--soft),transparent 55%)}
      .eng .stats div{flex:1;padding:0 22px;color:var(--muted);font-size:13px}
      .eng .stats div+div,.eng .trace{border-left:1px solid var(--line)}
      .eng b,.eng strong{font:700 15px var(--mono);font-variant-numeric:tabular-nums}
      .eng .stats b{display:block;color:var(--ink);font-size:26px;margin-top:5px}
      .eng .bar,.eng .detail{border-block:1px solid var(--line);gap:10px;padding:14px 22px;flex-wrap:wrap}
      .eng .bar strong{font-family:inherit;font-weight:700;font-size:17px}
      .eng select{background:var(--paper);color:inherit;font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:7px}
      .eng .meta,.eng .legend,.eng .note{color:var(--muted);font-size:13px}
      .eng .meta{margin-left:auto}
      .eng .plots{align-items:stretch}
      .eng .map,.eng .trace{padding:18px 22px;min-width:0}
      .eng .map{flex:4;background:radial-gradient(var(--line) .8px,transparent .9px) 0 0/13px 13px}
      .eng .trace{flex:6}
      .eng .legend{gap:14px;flex-wrap:wrap;min-height:24px}
      .eng .legend span{white-space:nowrap}
      .eng .legend strong{color:var(--ink);font-family:inherit;font-weight:700}
      .eng svg{display:block;width:100%;height:233px;overflow:visible}
      .eng .trace svg{cursor:crosshair;touch-action:pan-y}
      .eng .map path{cursor:pointer}
      .eng .detail{background:color-mix(in srgb,var(--accent) 5%,var(--paper))}
      .eng .detail b{font-size:18px}
      .eng .focus{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:0 22px 14px}
      .eng .focus button{display:flex;flex-wrap:wrap;align-items:center;gap:5px 12px;text-align:left;border:1px solid var(--line);padding:10px 12px;border-radius:8px;background:var(--paper);color:var(--ink)}
      .eng .focus button[aria-pressed=true]{background:color-mix(in srgb,var(--accent) 9%,var(--paper));border-color:var(--accent)}
      .eng .focus b{margin-left:auto;color:var(--bad);font-size:17px}
      .eng .section{font-weight:700;padding:14px 22px 10px}
      .eng .section small{font-weight:400;color:var(--muted);margin-left:10px}
      .eng .eng-matrix{padding:0 22px 12px;border-bottom:1px solid var(--line)}
      .eng .row{display:grid;grid-template-columns:65px repeat(20,minmax(0,1fr)) 67px;gap:4px;align-items:center;margin:4px 0}
      .eng .row button{font:12px var(--mono);min-height:27px;background:color-mix(in srgb,var(--tone) var(--alpha),var(--paper));border:0;border-radius:4px;padding:0;color:var(--ink)}
      .eng button{cursor:pointer}
      .eng .row button:first-child{background:transparent;text-align:left;font-size:13px;font-family:inherit}
      .eng .row button:first-child[aria-pressed=true]{color:var(--hot);font-weight:700}
      .eng .row button[data-current]{outline:1px solid var(--ink)}
      .eng .row button[aria-current=true]{outline:2px solid var(--accent)}
      .eng .row b{text-align:right;font-size:14px}
      .eng .axis{color:var(--muted);font:11px var(--mono);text-align:center}
      .eng .focus button:hover,.eng .row button:hover,.eng .split button:hover{outline:2px solid var(--accent)}
      .eng .detail{justify-content:space-between;border-bottom:0}
      .eng .detail span{color:var(--muted)}
      .eng .detail strong{color:var(--ink)}
      .eng .map path:hover{stroke-width:11}
      .eng .map path.active{stroke-width:11;filter:drop-shadow(0 0 4px var(--accent))}
      .eng .trace .split{margin-inline:6.13% 3.55%}
      .eng .trace svg{font:14px var(--mono)}
      @container garage (max-width:1000px){.eng .row button:not(:first-child){font-size:0}}
      @container garage (max-width:650px){
        .eng .section,.eng .focus,.eng .eng-matrix{padding-inline:12px}
        .eng .section small{display:block;margin:4px 0 0}
        .eng .focus{gap:6px}.eng .focus button{display:block;padding:7px}.eng .focus b{display:block;margin:3px 0;font-size:15px}
        .eng .focus small{display:block;font-size:10px;margin:3px 0}.eng .row{grid-template-columns:42px repeat(20,minmax(0,1fr)) 41px;gap:2px}
        .eng .row b{font-size:11px}.eng .axis{font-size:9px}.eng .axis span:nth-child(odd):not(:first-child){visibility:hidden}.eng .row button:first-child{font-size:11px}
        .eng .trace svg{font-size:19px}.eng .detail b{font-size:15px}
      }
      .eng .note{padding:12px 22px}
      .eng .split{display:grid;grid-template-columns:repeat(20,1fr);gap:3px;margin-top:4px}
      .eng .split button{background:var(--tone);opacity:.6;min-height:12px;padding:0;border:0;border-radius:2px}
      .eng .split button[aria-pressed=true]{opacity:1;outline:1px solid var(--ink);outline-offset:2px}
      .eng .map p{margin:0;text-align:center}
      @container garage (max-width:820px){
        .eng .plots{display:block}.eng .trace{border-left:0;border-top:1px solid var(--line)}
        .eng .map,.eng .trace,.eng .bar,.eng .detail,.eng .note{padding:12px}
        .eng .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:12px 0;padding:12px 0}
        .eng .stats div{padding:0 10px}.eng .stats b{font-size:20px}
        .eng .meta{margin:0;width:100%}.eng svg{height:auto;max-height:220px}
        .eng .bar strong{width:100%}.eng .legend{gap:8px}
      }
    </style>
    <div class="stats">${cards.map(([k,v])=>`<div>${k}<b>${v}</b></div>`).join('')}</div>
    <div class="bar"><strong>赛道诊断</strong><select aria-label="赛道"></select><select aria-label="比赛"></select><span class="meta"></span></div>
    <div class="body"></div>
    <div class="note">本地 Demo · 29 场排位数据。每场取自己和最快对手各自的最快非起步圈，按 0.5 秒采样估算。全圈等距划分 20 段，灰色表示差距小于 0.025 秒。</div>`
    const [track,event] = panel.querySelectorAll('select')
    for (const [key,t] of Object.entries(tracks)) track.add(new Option(t.name,key))
    track.value = 'spa'
    track.onchange = ()=>{
      selected = null
      event.replaceChildren()
      races.forEach((r,i)=>{
        if (r.track===track.value) event.add(new Option(`第 ${races.length-i} 场 · ${({dry:'晴天',rain:'雨天',showers:'阵雨'})[r.weather]||r.weather}`,i))
      })
      event.onchange()
    }
    let selected = null
    event.onchange = ()=>{
      const r = races[event.value], t = tracks[r.track], {mine,ref} = r
      const body = panel.querySelector('.body')
      panel.querySelector('.meta').textContent = `P${r.grid} → P${r.place}　${r.status} · 进站 ${r.stops} 次 · 罚时 ${r.penalty_sec} s`
      if (!mine) {body.innerHTML='<div class="note">本场没有完整飞驰圈，请切换比赛。</div>';return}
      const comparable = races.filter(row=>row.track===r.track && row.weather===r.weather && row.mine)
      function sectors(row) {
        const delta=row.mine.time.map((v,i)=>v-row.ref.time[i])
        return Array.from({length:20},(_,i)=>delta[i*10+10]-delta[i*10])
      }
      const diff = mine.time.map((v,i)=>v-ref.time[i])
      const gaps = sectors(r)
      const top = gaps.map((gap,i)=>({gap,i})).filter(a=>a.gap>0).sort((a,b)=>b.gap-a.gap).slice(0,3)
      selected ??= top[0]?.i ?? 0
      const sectorName = j=>'S'+String(j+1).padStart(2,'0')
      const range = j=>Math.round(t.length*j/20)+'–'+Math.round(t.length*(j+1)/20)+' m'
      const matrix=comparable.map(row=>({row,values:sectors(row),id:races.indexOf(row)}))
      const color = v=>Math.abs(v)<.025?'var(--muted)':v>0?'var(--bad)':'var(--good)'
      const x = i=>38+i*2.8, y = v=>203-v*.49
      const line = car=>car.speed.map((v,i)=>x(i)+','+y(v)).join(' ')
      const xs=t.path.map(p=>p[0]), ys=t.path.map(p=>p[1])
      const w=Math.max(...xs)-Math.min(...xs), h=Math.max(...ys)-Math.min(...ys)
      const scale=Math.min(365/w,190/h)
      const points=t.path.map(([a,b])=>[200+(a-Math.min(...xs)-w/2)*scale,111+(b-Math.min(...ys)-h/2)*scale])
      const segments=gaps.map((v,i)=>`<path data-i="${i}" d="M${points.slice(i*10,i*10+11).join(' L')}" stroke="${color(v)}"/>`).join('')
      body.innerHTML=`<div class="plots">
        <div class="map"><div class="legend"><strong>赛段用时差</strong><span style="color:var(--good)">● 领先</span><span style="color:var(--bad)">● 落后</span></div>
        <svg viewBox="0 0 400 222" aria-label="赛道分段时间差"><g fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="7">${segments}</g>
        <circle r="6" fill="var(--ink)" stroke="var(--paper)" stroke-width="2" pointer-events="none"/></svg>
        <p>单圈差距　<b style="color:${color(diff[200])}">${plus(diff[200])} s</b></p></div>
        <div class="trace"><div class="legend"><strong>速度 · km/h</strong>
        <span style="color:var(--hot)">━ 自己 L${mine.number}　${clock(mine.seconds)}</span>
        <span style="color:var(--good)">━ 最快对手 L${ref.number}　${clock(ref.seconds)}</span></div>
        <svg viewBox="0 0 620 240" preserveAspectRatio="none">
        ${[0,100,200,300,400].map(v=>`<path stroke="var(--line)" d="M38 ${y(v)}h560"/><text x="29" y="${y(v)+5}" text-anchor="end" fill="var(--muted)">${v}</text>`).join('')}
        ${[0,1,2,3,4].map(i=>`<text x="${x(i*50)}" y="228" text-anchor="middle" fill="var(--muted)">${Math.round(t.length*i/4)}m</text>`).join('')}
        <rect width="28" height="201" fill="var(--accent)" opacity=".12"/>
        <polyline points="${line(ref)}" fill="none" stroke="var(--good)" stroke-width="2"/>
        <polyline points="${line(mine)}" fill="none" stroke="var(--hot)" stroke-width="2.5"/>
        <line y2="203" stroke="var(--ink)" stroke-dasharray="4 4"/>
        <circle r="5" fill="var(--hot)"/><circle r="4" fill="var(--good)"/></svg>
        <div class="split">${gaps.map((v,i)=>`<button type="button" style="--tone:${color(v)}" title="第 ${i+1} 段　${plus(v)} s"></button>`).join('')}</div></div></div>
        <div class="detail"></div>
        <div class="section">本场丢时最多的赛段<small>选择赛段，查看速度差和跨场表现</small></div>
        <div class="focus">${top.map(({i,gap})=>`<button type="button" data-j="${i}"><strong>${sectorName(i)}</strong><small>${range(i)}</small><b>${plus(gap)} s</b></button>`).join('')}</div>
        <div class="section">同赛道 · 同天气<small>${matrix.length} 场　各段相对当场最快对手的用时差（秒）</small></div>
        <div class="eng-matrix">
          <div class="row axis"><span>场次</span>${gaps.map((v,i)=>`<span>${i+1}</span>`).join('')}<span>全圈</span></div>${matrix.map(({id,values})=>`<div class="row" data-id="${id}">
          <button type="button" aria-pressed="${id===+event.value}">第${races.length-id}场</button>
          ${values.map((v,i)=>`<button type="button" data-j="${i}" title="${sectorName(i)} · ${range(i)} · ${plus(v)} s" style="--tone:${color(v)};--alpha:${Math.min(70,12+Math.abs(v)*70)}%">${plus(v).replace(/^([+-])0[.]/,'$1.')}</button>`).join('')}
          <b>${plus(values.reduce((a,b)=>a+b,0))}</b></div>`).join('')}</div>`
      const svg=body.querySelector('.trace svg')
      const map=body.querySelector('.map')
      const detail=body.querySelector('.detail')
      function inspect(i) {
        const j=Math.min(19,Math.floor(i/10))
        map.querySelector('circle').setAttribute('cx',points[i][0])
        map.querySelector('circle').setAttribute('cy',points[i][1])
        map.querySelectorAll('path').forEach((el,n)=>el.classList.toggle('active',n===j))
        svg.querySelector('rect').setAttribute('x',x(j*10))
        for (const k of ['x1','x2']) svg.querySelector('line').setAttribute(k,x(i))
        svg.querySelectorAll('circle').forEach((dot,n)=>{
          dot.setAttribute('cx',x(i))
          dot.setAttribute('cy',y((n?ref:mine).speed[i]))
        })
        const lost=matrix.filter(m=>m.values[j]>=.025).length
        detail.innerHTML=`<strong>${sectorName(j)}　${range(j)}</strong>
          <span>本段 <b style="color:${color(gaps[j])}">${plus(gaps[j])} s</b></span>
          <span>${Math.round(i*t.length/200)} m 处　<b style="color:var(--hot)">${mine.speed[i]}</b> / <b style="color:var(--good)">${ref.speed[i]}</b> km/h</span>
          <span>同天气 <strong>${lost} / ${matrix.length}</strong> 场落后</span>`
      }
      function choose(j) {
        selected=j
        body.querySelectorAll('.split button').forEach((b,n)=>b.setAttribute('aria-pressed',n===j))
        body.querySelectorAll('.focus button').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.j===j))
        body.querySelectorAll('.row [data-j]').forEach(b=>{
          b.toggleAttribute('data-current',+b.dataset.j===j)
          b.setAttribute('aria-current',+b.dataset.j===j && b.parentElement.dataset.id===event.value)
        })
        inspect(j*10+5)
      }
      body.querySelectorAll('.split button,.map path').forEach((el,i)=>el.onclick=()=>choose(i%20))
      body.querySelectorAll('.focus button').forEach(b=>b.onclick=()=>choose(+b.dataset.j))
      body.querySelectorAll('.row button').forEach(b=>b.onclick=()=>{
        const id=b.parentElement.dataset.id
        if (b.dataset.j!=null) selected=+b.dataset.j
        if (id===event.value) return choose(selected)
        event.value=id
        event.onchange()
      })
      function indexAt(e) {
        const box=svg.getBoundingClientRect()
        return Math.max(0,Math.min(200,Math.round(((e.clientX-box.left)*620/box.width-38)/2.8)))
      }
      svg.onpointermove=e=>inspect(indexAt(e))
      svg.onpointerleave=()=>inspect(selected*10+5)
      svg.onclick=e=>choose(Math.min(19,Math.floor(indexAt(e)/10)))
      choose(selected)
    }
    track.onchange()
  }
}
