/**
 * AIF1 · Arena 网页接入 / Drop-in, no build step
 *
 * 在 UTF-8 页面的正文需要显示的位置插入下面一行，按需去掉 data-src。
 * <script src="/aif1-arena.js" data-view="episode" data-src="/race.json"></script>
 * 排位页改用 data-view="rank"。路径由站方提供，均相对当前页面。
 *
 * 已有前端也可只引入一次脚本，再在任意位置写 <aif1-arena view="rank"></aif1-arena>。
 * const panel = document.querySelector('aif1-arena')
 * panel.data = { label: '上海站', boardLabel: '赛季总榜', result, board, links: {
 *   play: '/play/', battle: '/bots/', replay: '/replay/', submit: '/submit/', rules: '/rules/', rank: '/rank/'
 * }}
 * result 取自 race.py 的 names、score、stats。board 取自 ladder board 的 JSON。
 * 也接受单独的赛果、单独的榜单，或 Arena 榜单的 entries 数组所在对象。
 * 文件应作为外部普通脚本加载，数据地址需可通过 HTTP(S) 访问。可调用 panel.reload() 刷新。
 * 自动跟随 Arena 的 --mw-* 主题变量。独立嵌入跟随系统，亦可在根元素设置 data-theme="dark" 或 "light"。
 * 仅提供公开字段。站方负责登录、提交、分页和回放托管。更新时重新赋值即可。
 */
;(() => {
  const tag = 'aif1-arena'
  const script = document.currentScript
  const tracks = {shanghai:'上海', monaco:'摩纳哥', barcelona:'巴塞罗那', miami:'迈阿密',
    monza:'蒙扎', silverstone:'银石', suzuka:'铃鹿', spa:'斯帕', baku:'巴库'}
  const template = document.createElement('template')
  template.innerHTML = `
    <style>
      :host{display:block;min-width:0;container-type:inline-size;color-scheme:light dark;
        background:var(--mw-bg,light-dark(#faf8f3,#171613));
        --paper:var(--mw-surface,light-dark(#fffefa,#1f1e1a));
        --line:var(--mw-line,light-dark(#e3e2d8,#33312b));--ink:var(--mw-text,light-dark(#242621,#ece9e1));
        --muted:var(--mw-muted,light-dark(#696c62,#aaa599));--accent:var(--mw-accent,light-dark(#b5481c,#f0915f));
        --soft:var(--mw-sunken,light-dark(#f1f0e8,#272520));
        --mono:var(--mw-mono,Consolas,monospace);--radius:var(--mw-r-3,14px)}
      :host-context([data-theme=light]){color-scheme:light}
      :host-context([data-theme=dark]){color-scheme:dark}
      *{box-sizing:border-box}
      [hidden]{display:none!important}
      article{color:var(--ink);font:16px/1.6 var(--mw-font,system-ui,"Microsoft YaHei",sans-serif);
        margin:auto;max-width:var(--mw-max,1160px);overflow-wrap:anywhere;text-align:left}
      h1,h2,h3,p{margin:0}
      h1,h2{line-height:1.25;letter-spacing:-.025em}
      h1{font-size:32px}h2{font-size:23px}h3{font-size:16px}
      a,button,input{font:inherit;color:inherit}
      button,a{cursor:pointer;text-decoration:none}
      button,a.action{display:inline-flex;align-items:center;justify-content:center;min-height:40px;
        padding:8px 16px;border:1px solid var(--line);border-radius:9px;background:var(--paper);
        font-size:14px;font-weight:650}
      a.primary{background:var(--mw-accent-bg,light-dark(#c4532a,#e8754a));
        color:var(--mw-on-accent,light-dark(white,#1b120c));border-color:transparent}
      :is(button,a.action):hover{filter:brightness(.92)}
      :focus-visible{outline:3px solid var(--mw-brand,#df6636);outline-offset:2px}
      .hero{position:relative;isolation:isolate;overflow:hidden;background:#161b22;color:white;
        border-radius:var(--radius);padding:clamp(22px,4cqw,50px)}
      .hero svg{position:absolute;z-index:-2;right:-2%;top:0;height:100%;width:63%}
      .hero:before{content:"";position:absolute;inset:0;z-index:-1;
        background:linear-gradient(90deg,#131922 0%,#131922 39%,transparent 68%)}
      .kicker{color:#ffac75;font:700 13px/1.5 var(--mono);letter-spacing:.09em}
      .hero h1{font-size:clamp(32px,4.5cqw,54px);margin:12px 0}
      .hero p{max-width:46%;color:#e0e4ea;line-height:1.8}
      nav,.head{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
      .hero nav{margin-top:24px}
      .hero .action,.hero button{background:#181d25dc;border-color:#ffffff52}
      .hero .primary{background:#ff9457;color:#251911;border-color:transparent}
      .facts,.rules{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
      .facts{margin:20px 0;text-align:center;gap:0}
      .facts div+div{border-left:1px solid var(--line)}
      .facts b{display:block;font:700 25px/1.3 var(--mono)}
      small,.rules p,.facts span,.note,summary{font-size:14px;color:var(--muted)}
      section{margin-top:32px;scroll-margin-top:calc(var(--mw-header-h,64px) + 16px)}
      section:first-child,.rank-only{margin-top:0}
      .head{justify-content:space-between;margin-bottom:16px}
      .rules div,.box{border:1px solid var(--line);border-radius:var(--radius);background:var(--paper)}
      .rules div{padding:18px 20px}
      .rules h3{margin-bottom:6px}
      .rules h3 span{color:var(--accent);font:700 14px var(--mono);margin-right:10px}
      .text-link{color:var(--accent);font-size:14px;font-weight:600}
      .text-link:hover{text-decoration:underline}
      .box{overflow:auto}
      table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}
      th,td{padding:13px 18px;text-align:right;font-variant-numeric:tabular-nums}
      th{font-weight:500;color:var(--muted);background:var(--soft)}
      td{border-top:1px solid var(--line);font-family:var(--mono)}
      tr:hover td{background:var(--mw-hover,light-dark(#f5f4ec,#2a2823))}
      th:first-child,td:first-child{width:64px;text-align:center}
      th:nth-child(2),td:nth-child(2){text-align:left;white-space:normal;min-width:120px}
      td:nth-child(2){font-family:var(--mw-font,system-ui,sans-serif);font-weight:650}
      td small{display:block;font-weight:400;font-size:12px}
      td.medal,td.score{color:var(--accent);font-weight:700}
      .toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
      input{border:1px solid var(--line);border-radius:9px;background:var(--paper);padding:9px 12px;
        font-size:15px;width:min(100%,340px);min-height:42px}
      input::placeholder{color:var(--muted);opacity:1}
      .empty{padding:26px;text-align:center;color:var(--muted)}
      .note{margin-top:8px}
      summary{cursor:pointer;padding-block:10px}
      [role=status]:not(:empty){padding:16px 0}
      @container (max-width:800px){
        .hero p{max-width:58%}.rules{gap:10px}.rules div{padding:14px}
        td,th{padding:12px 10px}.optional{display:none}
      }
      @container (max-width:620px){
        .hero{padding:180px 20px 22px}.hero svg{width:100%;height:210px;right:0}
        .hero:before{background:linear-gradient(0deg,#131922 calc(100% - 180px),transparent calc(100% - 100px))}
        .hero p{max-width:none;font-size:15px}.hero nav{margin-top:18px}
        .rules{grid-template-columns:1fr}.facts b{font-size:20px}.facts span{font-size:13px}
        h1{font-size:26px}h2{font-size:21px}section{margin-top:24px}
        td,th{padding:11px 7px}th:first-child,td:first-child{width:42px}
        td:nth-child(2),th:nth-child(2){min-width:72px}.detail{display:none}
        table{font-size:13px}input{flex:1;min-width:150px;font-size:16px}
      }
    </style>
    <article lang="zh-CN">
      <div id="episode">
        <header class="hero">
          <svg aria-hidden="true" viewBox="0 0 700 360" preserveAspectRatio="xMidYMid slice">
            <defs>
              <linearGradient id="road" x2="0" y2="1">
                <stop stop-color="#191e27"/><stop offset=".52" stop-color="#38414b"/><stop offset="1" stop-color="#181d24"/>
              </linearGradient>
              <linearGradient id="paint" x2="0" y2="1">
                <stop stop-color="#a93416"/><stop offset=".16" stop-color="#ff8841"/><stop offset=".5" stop-color="#ffb36b"/>
                <stop offset=".7" stop-color="#ff7027"/><stop offset="1" stop-color="#9c2b12"/>
              </linearGradient>
              <linearGradient id="rubber" x2="1" y2="0">
                <stop stop-color="#080a0d"/><stop offset=".35" stop-color="#30333a"/><stop offset="1" stop-color="#0b0e13"/>
              </linearGradient>
              <g id="wheel">
                <rect x="-38" y="-20" width="76" height="40" rx="9" fill="url(#rubber)" stroke="#090b0e" stroke-width="3"/>
                <path d="M-29 -19H29M-29 19H29" stroke="#f59f40" stroke-width="2"/>
              </g>
              <g id="half">
                <path d="M-144 0l-35 -70 59 63 11 -61 32 59M110 0l25 -63 46 56" fill="none" stroke="#10131a" stroke-width="8"/>
                <use href="#wheel" x="-144" y="-78"/><use href="#wheel" x="153" y="-78"/>
                <path d="M-235 0l-4 -93 39 -5 14 74 115 3 25 -35 149 3 48 21 35 2v30" fill="#0d1118"/>
                <path d="M-239 -93l7 86m6 -81 7 69m-5 -70 19 -3 3 10" stroke="#f97632" fill="none" stroke-width="5"/>
                <path d="M-215 0l5 -7 123 -10 40 -9 13 -23q27 -13 77 1l80 27 67 16v5" fill="url(#paint)"/>
                <path d="M-28 -39q31 -17 101 12l-30 1 -58 -4z" fill="#141a22"/>
                <path d="M-38 -27l-9 -28 -12 -3" fill="none" stroke="#ff8841" stroke-width="5"/>
                <path d="M199 0v-68h45V0" fill="#0c1016" stroke="#424752" stroke-width="2"/>
                <path d="M198 -68h49M234 -65V0" stroke="#ff7432" stroke-width="5"/>
              </g>
            </defs>
            <path fill="url(#road)" d="M0 0h700v360H0z"/>
            <g transform="translate(360 175) rotate(-16)">
              <path stroke="#e86436" stroke-width="32" d="M-550 -145h1100"/>
              <path stroke="#ebe7df" stroke-dasharray="58 58" stroke-width="32" d="M-550 -145h1100"/>
              <path stroke="#fff" opacity=".64" stroke-width="4" d="M-550 -122h1100M-550 135h1100"/>
              <path stroke="#fff" opacity=".18" stroke-width="2" d="M-480 -109h340M60 -112h400M-30 113h230M-380 107h270M260 49h150M300 59h150"/>
              <ellipse cy="12" rx="252" ry="76" fill="#000" opacity=".34"/>
              <use href="#half"/><use href="#half" transform="scale(1 -1)"/>
              <path d="M-65 0Q-45 -35 18 -19L112 0 18 19Q-45 35 -65 0" fill="#171b23"/>
              <circle r="15" cx="-12" fill="#dce8eb"/><path d="M-21 -10v20" stroke="#252e38" stroke-width="7"/>
              <path d="M12 -19Q-70 -24 -47 0Q-70 24 12 19M-64 0h24" fill="none" stroke="#f8833a" stroke-width="5"/>
              <text x="29" y="7" fill="white" font-family="Arial,sans-serif" font-size="20" font-weight="900" font-style="italic">AIF1</text>
            </g>
          </svg>
          <div class="kicker" id="label"></div>
          <h1>AIF1 方程式赛车</h1>
          <p>设计赛车，编写 AI 车手。从排位赛的飞驰圈到正赛的最后一次进站，每一步都由你的程序决定。</p>
          <nav aria-label="赛事入口"></nav>
        </header>
        <div class="facts">
          <div><b>8</b><span>天梯赛道</span></div><div><b>12</b><span>日常赛圈数</span></div>
          <div><b>10 ms</b><span>常规单步预算</span></div>
        </div>
        <section>
          <div class="head"><h2>规则速览</h2></div>
          <div class="rules">
            <div><h3><span>01</span>排位发车</h3><p>每队单车跑一圈，按计时成绩决定发车顺序。日常天梯每场最多八队同场。</p></div>
            <div><h3><span>02</span>程序驾驶</h3><p>每 0.1 秒决定目标速度、横向位置和增压。首步可用 1000 毫秒，此后每步 10 毫秒。</p></div>
            <div><h3><span>03</span>进站策略</h3><p>多圈赛至少使用两种配方。观察胎温和磨损，提前预约换胎，未执行的罚时计入成绩。</p></div>
          </div>
        </section>
        <section id="race" hidden><div class="head"><h2>正赛成绩</h2></div></section>
      </div>
      <section id="rank" hidden>
        <div class="head"><h2>车队总榜</h2><nav aria-label="排位入口"></nav></div>
        <div class="toolbar"><input type="search" aria-label="搜索车队、Bot 或作者" placeholder="搜索车队、Bot 或作者">
          <small aria-live="polite"></small></div>
        <div id="rows"></div>
      </section>
      <div role="status"></div>
    </article>`

  function node(name, text, cls) {
    const el = document.createElement(name)
    if (text != null) el.textContent = text
    if (cls) el.className = cls
    return el
  }

  function address(value) {
    if (typeof value !== 'string' || !value.trim()) return
    try {
      const url = new URL(value, document.baseURI)
      if (['http:', 'https:'].includes(url.protocol) ||
          (location.protocol === 'file:' && url.protocol === 'file:' && !url.host)) return url.href
    } catch { return }
  }

  function link(parent, text, path, cls = 'action') {
    const href = address(path)
    if (!href) return
    const anchor = node('a', text, cls)
    anchor.href = href
    parent.append(anchor)
  }

  function table(parent, label, headers, rows) {
    const box = node('div', null, 'box')
    parent.replaceChildren(box)
    if (!rows.length) {
      box.append(node('div', '暂无匹配记录', 'empty'))
      return
    }
    const grid = node('table')
    grid.setAttribute('aria-label', label)
    const head = grid.createTHead().insertRow()
    for (const [title, cls] of headers) head.append(node('th', title, cls))
    const body = grid.createTBody()
    for (const values of rows) {
      const tr = body.insertRow()
      values.forEach((value, i) => {
        const td = tr.insertCell()
        td.className = headers[i][1] || ''
        if (i === 0 && value > 0 && value <= 3) td.classList.add('medal')
        if (value instanceof HTMLElement) td.append(value)
        else td.textContent = value ?? '—'
      })
    }
    box.append(grid)
  }

  function clock(seconds) {
    const ms = Math.round(seconds * 1000)
    return Math.floor(ms / 60000) + ':' + (ms % 60000 / 1000).toFixed(3).padStart(6, '0')
  }

  function showRace(section, result) {
    const {names, score, stats} = result
    if (!Array.isArray(names) || !Array.isArray(score) || names.length !== score.length ||
        !Array.isArray(stats?.cars) || stats.cars.length !== names.length || !score.every(Number.isFinite))
      throw Error('赛果需要一一对应的 names、score 和 stats.cars。')
    const title = [tracks[stats.track] || stats.track, stats.winner_laps && stats.winner_laps + ' 圈', '正赛成绩']
      .filter(Boolean).join(' · ')
    section.querySelector('h2').textContent = title
    // 以裁判得分为准，保留同分并列。 Keep referee order and ties.
    const order = names.map((_, i) => i).sort((a, b) => score[b] - score[a])
    const rows = order.map(i => {
      const car = stats.cars[i]
      const dq = car.flag === 'BLACK' || car.status === 'DSQ'
      const out = car.flag === 'RETIRED' || car.retired || car.classified === false
      const raw = car.classified ? car.lap_start ?? car.finish : car.finish
      const time = car.adjusted_time ?? (Number.isFinite(raw) ? raw + (car.penalty_s || 0) : null)
      const ranked = !dq && !out && Number.isFinite(time)
      return [ranked ? order.findIndex(j => score[j] === score[i]) + 1 : '—', names[i],
        car.completed, car.stops, ranked ? clock(time) : dq ? 'DSQ' : 'DNF']
    })
    const content = node('div')
    table(content, title, [['名次'], ['车手'], ['圈数','detail'], ['进站'], ['最终成绩','score']], rows)
    section.append(content)
    section.hidden = false
  }

  function showBoard(section, board, query) {
    const entries = board.standings ?? board.entries
    if (!Array.isArray(entries)) throw Error('榜单需要 standings 或 entries 数组。')
    const input = section.querySelector('input')
    input.value = query
    const rows = section.querySelector('#rows')
    const local = Array.isArray(board.standings)
    const headers = [['名次'], [local ? '车队' : 'Bot / 作者'], ['实力分','score'],
      [local ? '95% 重抽区间' : '标准误','detail'], ['场次']]
    if (local) headers.push(['对手','optional'], ['赛道','optional'])
    const items = entries.map(entry => {
      const name = entry.team ?? entry.name
      if (typeof name !== 'string' || !Number.isFinite(entry.rating))
        throw Error('每行需要车队名或 Bot 名及数值 rating。')
      const title = node('span', name)
      const author = [entry.author_nick, entry.github_login].filter(Boolean).join(' · ')
      const info = [author, entry.version != null && 'v' + entry.version, entry.provisional && '定位中']
        .filter(Boolean).join(' · ')
      if (info) title.append(node('small', info))
      const interval = entry.bootstrap_95
      const error = local ? (Array.isArray(interval) ? interval.join(' – ') : null) : entry.se
      const values = [entry.rank, title, entry.rating.toFixed(2), error, entry.races ?? entry.games_played]
      if (local) values.push(entry.opponents, entry.tracks && Object.keys(entry.tracks).length)
      return {key: (name + ' ' + author).toLowerCase(), values}
    })
    function filter() {
      const term = input.value.trim().toLowerCase()
      const hits = items.filter(item => item.key.includes(term))
      section.querySelector('small').textContent = hits.length + ' / ' + items.length + (local ? ' 支车队' : ' 个 Bot')
      table(rows, 'AIF1 排位总榜', headers, hits.map(item => item.values))
    }
    input.oninput = filter
    filter()
    if (board.has_more) section.append(node('p', '仅显示已加载的条目，搜索范围为当前列表。', 'note'))
    if (local) {
      const details = node('details')
      details.append(node('summary', '实力分如何计算？'), node('p',
        '初始分为 1500。同场名次拆成两两比较，再按赛道类型等权计算。95% 区间来自按赛道重抽的结果，未提供时显示横线。', 'note'))
      section.append(details)
    }
    section.hidden = false
  }

  class ArenaPanel extends HTMLElement {
    static observedAttributes = ['view', 'src']
    #root = this.attachShadow({mode:'open'})
    #data = {}
    #request

    connectedCallback() {
      // 支持脚本晚于宿主数据加载。 Upgrade properties assigned before registration.
      if (Object.hasOwn(this, 'data')) {
        const value = this.data
        delete this.data
        this.data = value
      } else if (this.hasAttribute('src')) this.reload()
      else this.#render()
    }
    disconnectedCallback() { this.#request?.abort() }
    attributeChangedCallback(name, old, value) {
      if (!this.isConnected || !this.#root.firstChild || value === old) return
      if (name === 'src') this.reload()
      else this.#render()
    }
    set data(value) {
      this.#request?.abort()
      this.#data = value
      if (this.isConnected) this.#render()
    }
    get data() { return this.#data }
    async reload() {
      this.#request?.abort()
      const src = this.getAttribute('src')
      if (!src) { this.data = {}; return }
      const request = this.#request = new AbortController()
      this.#data = {}
      this.#render('正在载入赛事数据…')
      try {
        const url = address(src)
        if (!url) throw Error()
        const res = await fetch(url, {signal:request.signal})
        if (!res.ok) throw Error()
        const value = await res.json()
        if (!request.signal.aborted) this.data = value
      } catch {
        if (request.signal.aborted) return
        this.#render('赛事数据加载失败，请检查数据地址。 ')
        const retry = node('button', '重试')
        retry.type = 'button'
        retry.onclick = () => this.reload()
        this.#root.querySelector('[role=status]').append(retry)
      }
    }
    #render(message = '') {
      const $ = selector => this.#root.querySelector(selector)
      const query = $('input')?.value || ''
      this.#root.replaceChildren(template.content.cloneNode(true))
      const status = $('[role=status]')
      status.textContent = message
      const onlyRank = this.getAttribute('view') === 'rank'
      $('#episode').hidden = onlyRank
      const panel = $('#rank')
      if (onlyRank) {
        panel.className = 'rank-only'
        panel.querySelector('h2').replaceWith(node('h1', 'AIF1 · 排位总榜'))
        panel.hidden = false
        panel.querySelector('.toolbar').hidden = true
      }
      const data = this.#data
      if (!data || typeof data !== 'object' || Array.isArray(data)) {
        status.textContent = '请提供赛事 JSON 对象。'
        return
      }
      const links = data.links || {}
      if (data.boardLabel) panel.querySelector('h1,h2').textContent = data.boardLabel
      const nav = $('.hero nav')
      $('#label').textContent = data.label || 'AI 算法对抗赛  /  AIF1'
      link(nav, '人机对战', links.play, 'action primary')
      link(nav, 'Bot 对战', links.battle)
      link(nav, '看精选回放', links.replay, nav.childElementCount ? 'action' : 'action primary')
      link(nav, '排位总榜', links.rank)
      link($('.rules').previousElementSibling, '完整规则 ↗', links.rules, 'text-link')
      link(panel.querySelector('nav'), '提交 Bot', links.submit, 'action primary')
      const result = data.result ?? (data.stats ? data : null)
      const board = data.board ?? (data.standings || data.entries ? data : null)
      if (!onlyRank && !board) link(nav, '提交 Bot', links.submit)
      const errors = []
      if (!onlyRank && result) {
        try { showRace($('#race'), result) }
        catch (e) { errors.push(e.message) }
      }
      if (board) {
        try {
          showBoard(panel, board, query)
          panel.querySelector('.toolbar').hidden = false
        } catch (e) { errors.push(e.message) }
      } else if (onlyRank && !message) errors.push('暂无排位数据。')
      if (errors.length) status.textContent = errors.join(' ')
      if (!onlyRank && !address(links.rank) && !panel.hidden) {
        const jump = node('button', '排位总榜 ↓')
        jump.type = 'button'
        jump.onclick = () => {
          panel.scrollIntoView({block:'start'})
          panel.querySelector('input').focus({preventScroll:true})
        }
        nav.append(jump)
      }
      if (!nav.childElementCount) nav.hidden = true
    }
  }

  if (!customElements.get(tag)) customElements.define(tag, ArenaPanel)
  if (script?.hasAttribute('data-view')) {
    const panel = document.createElement(tag)
    panel.setAttribute('view', script.dataset.view)
    if (script.dataset.src) panel.setAttribute('src', script.dataset.src)
    script.before(panel)
  }
})()
