const app = document.querySelector('#app')
const account = document.querySelector('#account')
const robot = document.querySelector('#robot').innerHTML
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
let state, selected, mode = 'parent', registering = false, setup = false, stopMic, reply, busy = false
let toastTimer
let needsPairing = false
let challenge = ''
let chartMetric = 'seconds'
function notice(message) {
  const box = document.querySelector('#notice')
  box.textContent = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => box.textContent = '', 7000)
}
async function api(path, body) {
  const audio = body instanceof Int16Array
  const options = body === undefined ? {} : {method:'POST',headers:{'Content-Type':audio?'application/octet-stream':'application/json'},body:audio?body:JSON.stringify(body)}
  if (path === 'audio' || path === 'chat') options.headers['X-Coco-Playback'] = 'deferred'
  if (audio && !document.querySelector('#careful-mic')?.checked) options.headers['X-Coco-Recognition'] = 'quick'
  const res = await fetch('/api/'+path, options)
  const data = await res.json()
  if (!res.ok) {
    if (res.status === 401 && state) {state = null; reply = null; auth()}
    throw new Error(data.error || 'Request failed.')
  }
  return data
}
function showReply(result) {
  reply = result
  render()
  if (!result.ticket) return
  api('play', {ticket:result.ticket}).then(() => {
    result.played = true
  }).catch(err => {
    if (reply === result) notice(err.message)
  })
}
function auth() {
  account.replaceChildren()
  app.innerHTML = `<section class="auth"><aside class="poster"><small>COCO / DESK COMPANION</small>${robot}<h2>A little company for your day.</h2></aside>
  <div class="login"><h1>${registering?'Meet Coco.':'Welcome back.'}</h1><p>${registering?'Create the parent account for your family.':'Sign in to your family workspace.'}</p>
  <div class="modes" aria-label="Account mode"><button data-action="parent" aria-pressed="${mode==='parent'}" class="${mode==='parent'?'active':''}">Parent</button><button data-action="child" aria-pressed="${mode==='child'}" class="${mode==='child'?'active':''}">Child</button></div>
  <form id="auth"><label>Username<input name="name" autocomplete="username" minlength="2" maxlength="32" required></label><label>Password<input name="password" type="password" autocomplete="${registering?'new-password':'current-password'}" minlength="${registering?8:1}" maxlength="128" required></label>
  ${registering?'<span class="quiet">Use at least 8 characters.</span>':''}
  ${registering && needsPairing?'<button type="button" data-action="pair">Hear setup code on Coco</button><label>Parent setup code<input name="pairing" autocapitalize="none" spellcheck="false" required></label>':''}
  <p class="error" role="alert"></p><button class="primary">${registering?'Create parent account':'Sign in'}</button></form>
  ${setup && mode==='parent'?`<button class="link" data-action="register">${registering?'Already set up? Sign in':'Set up a parent account'}</button>`:''}
  ${mode==='child'?'<p class="quiet">Use the account your parent created for you.</p>':'<p><a href="/admin">Unit admin</a></p>'}</div></section>`
}
async function refresh(day = state?.day) {
  state = await api('dashboard'+(day?'?day='+encodeURIComponent(day):''))
  if (!state.children.some(c=>c.id===selected)) selected = state.children[0]?.id
  render()
}
const current = () => state.children.find(c=>c.id===selected)
function duration(seconds) {
  return seconds >= 60 ? Math.floor(seconds/60) + ' min ' + seconds%60 + ' sec' : seconds + ' sec'
}
function progressCard(progress) {
  const minutes = chartMetric === 'seconds'
  const values = progress.days.map(d => minutes ? d.seconds/60 : d.chats)
  const top = Math.max(1, Math.ceil(Math.max(...values)))
  const points = values.map((v,i) => [38 + 44*i, 88 - 70*v/top])
  const labels = progress.days.map((d,i) => {
    const [x,y] = points[i]
    const value = minutes ? duration(d.seconds) : d.chats + ' messages'
    return `<circle cx="${x}" cy="${y}" r="3" fill="#6551ae"><title>${d.day} · ${value}</title></circle><text x="${x}" y="107" text-anchor="middle">${d.day.slice(5)}</text>`
  }).join('')
  const tasks = Object.entries(progress.tasks).map(([title,sec]) => `<li>${esc(title)} · ${duration(sec)}</li>`).join('')
  return `<section class="card"><h2>Progress tracker</h2><label>Past seven days<select id="chart-metric"><option value="seconds">Task time (minutes)</option><option value="chats" ${minutes?'':'selected'}>Messages to Coco</option></select></label>
    <svg viewBox="0 0 330 116" width="100%" role="img" aria-label="Seven-day ${minutes?'task minutes':'message count'} line chart" font-size="10" fill="currentColor"><path d="M38 18V88H302" stroke="#b4b1be" fill="none"/><text x="2" y="22">${top}</text><text x="18" y="91">0</text><polyline points="${points.map(p=>p.join(',')).join(' ')}" fill="none" stroke="#6551ae" stroke-width="2.5"/>${labels}</svg>
    <details><summary>Daily chart values</summary><ul>${progress.days.map(d=>`<li>${d.day} · ${minutes?duration(d.seconds):d.chats+' messages'}</li>`).join('')}</ul></details>
    <h3>Timed tasks on ${state.day}</h3>${tasks?'<ul>'+tasks+'</ul>':'<p>No task time recorded for this date.</p>'}
    <button data-action="refresh-progress">Refresh totals</button></section>`
}
const profileDialog = `<dialog id="profile"><div class="section-head"><h2>Add a child</h2><button data-action="close" aria-label="Close">×</button></div><form id="newchild"><label>Child username<input name="name" required minlength="2" maxlength="32" autocomplete="off"></label><label>Password<input name="password" type="password" required minlength="8" maxlength="128" autocomplete="new-password"></label><p class="error" role="alert"></p><button class="primary">Create child account</button></form></dialog>`
function render() {
  const parent = state.role==='parent', c = current()
  account.innerHTML = `<span class="quiet">${esc(state.name)}</span>${parent?'<a href="/admin">Unit admin</a>':''}<button data-action="logout">Sign out</button>`
  const count = c?.tasks.filter(t=>t.done).length || 0
  app.innerHTML = `<div class="intro"><div><h1>${parent?'Family workspace':'Hello, '+esc(state.name)+'.'}</h1><p>${parent?'Manage your children’s routines and companion settings.':'Your tasks and your desk companion.'}</p></div>${parent?'<button class="primary" data-action="add">＋ Add child</button>':''}</div>${profileDialog}
  ${parent?'<section class="card"><label for="speaker-volume">Pi speaker volume</label><input id="speaker-volume" type="range" min="0" max="100" disabled><output for="speaker-volume" id="speaker-level" role="status">Reading volume…</output><p><button data-action="oled">Test OLED expressions</button></p><p id="oled-status" role="status"></p></section>':''}
  ${!c?`<section class="summary"><div><h2>Add your first child</h2><p>Create their login to start assigning daily tasks.</p></div><div class="mini">${robot}</div></section>`:
  `<div class="toolbar">${parent?`<label>Child profile<select id="child">${state.children.map(x=>`<option value="${x.id}" ${x.id===c.id?'selected':''}>${esc(x.name)}</option>`).join('')}</select></label>`:''}<label>Activity date<input type="date" id="day" value="${state.day}"></label></div>
  <div class="workspace"><div class="stack"><section class="summary"><div><h2>${parent?esc(c.name)+'’s day':'My day'}</h2><p>${count} of ${c.tasks.length} tasks complete</p></div><div class="mini">${robot}</div></section>
  <section class="card"><div class="section-head"><h2>Daily tasks</h2><span class="tag">${count} done</span></div>
  ${c.tasks.length?`<ul class="tasks">${c.tasks.map(t=>`<li class="task"><label class="${t.done?'done':''}"><input type="checkbox" data-task="${t.id}" ${t.done?'checked':''} ${!parent && state.day!==state.today?'disabled':''}>${esc(t.title)}</label>${parent?`<button data-remove="${t.id}" aria-label="Remove ${esc(t.title)}">Remove</button>`:!t.done && state.day===state.today?`<button data-timer="${t.id}" data-running="${c.progress.active!==t.id}">${c.progress.active===t.id?'Pause timer':'Start timer'}</button>`:''}</li>`).join('')}</ul>`:'<p class="empty">No tasks assigned for this day.</p>'}
  ${parent?'<form class="inline" id="task"><input required name="title" maxlength="120" placeholder="New daily task" aria-label="New daily task"><button class="primary">Add</button></form>':''}</section>
  <div id="progress">${progressCard(c.progress)}</div><section class="card"><h2>Daily activity</h2>${c.events.length?`<ul class="events">${c.events.map(e=>`<li><time>${esc(e.clock)}</time>${esc(e.detail)}</li>`).join('')}</ul>`:'<p>No activity recorded for this day.</p>'}</section></div><div class="stack">
  ${parent?`<section class="card"><h2>Parent controls</h2><form id="settings"><label>System prompt<textarea name="prompt" maxlength="1500" placeholder="How should Coco help this child?">${esc(c.prompt)}</textarea></label><span class="quiet">With Groq enabled, Coco sends chat text, recent turns, these instructions and today's task titles to Groq. Microphone audio stays on the Pi after upload.</span><label class="check"><input name="voice" type="checkbox" ${c.voice?'checked':''}>Allow microphone and spoken replies</label><label class="check"><input name="paused" type="checkbox" ${c.paused?'checked':''}>Pause child sign-in</label><label>Reset child password<input type="password" name="password" minlength="8" maxlength="128" autocomplete="new-password" placeholder="Leave blank to keep current password"></label><p class="error" role="alert"></p><button class="primary">Save controls</button></form></section>`:
  `<section class="card"><h2>Talk with Coco</h2><p>Tell Coco about your day, ask for a story, or look at your next task together.</p>${reply?`<p class="msg"><strong>You</strong><br>${esc(reply.message)}</p><div class="msg"><strong>Coco</strong>${reply.reply.split(/\n+/).filter(Boolean).map(line=>`<p>${esc(line)}</p>`).join('')}</div>${reply.voice&&!reply.ticket&&!reply.played?'<p class="quiet">Pi speaker unavailable. Your reply is shown above.</p>':''}`:''}
  <form id="chat"><label>Message<input name="message" required maxlength="1000" placeholder="What’s on your mind?"></label><button class="primary">Send message</button></form><p>${c.voice?'<button data-action="mic">Use microphone</button><label class="check"><input id="careful-mic" type="checkbox">Use more accurate recognition (slower)</label>':'Voice is turned off by your parent.'}</p><p id="voice-status" role="status"></p></section>`}
  </div></div>`}`

  const careful = document.querySelector('#careful-mic')
  if (careful) careful.checked = sessionStorage.getItem('careful-mic') === 'true'
  if (parent) bindVolume()
}
async function bindVolume() {
  const slider = document.querySelector('#speaker-volume')
  const label = document.querySelector('#speaker-level')
  function display(result) {
    slider.value = result.muted ? 0 : result.percent
    label.textContent = result.muted ? 'Muted' : result.percent + '%'
    slider.disabled = false
  }
  slider.oninput = () => { label.textContent = slider.value + '%' }
  slider.onchange = async () => {
    slider.disabled = true
    try { display(await api('volume', {percent:Number(slider.value)})) }
    catch (error) {
      notice(error.message)
      try { display(await api('volume')) } catch (readError) { label.textContent = readError.message }
    }
  }
  try { display(await api('volume')) }
  catch (error) { label.textContent = error.message }
}
async function record(button) {
  if (stopMic) {stopMic();return}
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) throw Error('Microphone access needs localhost or trusted HTTPS and a compatible browser.')
  const status = document.querySelector('#voice-status')
  const recording = String(Date.now()) + '-' + Math.random().toString(36).slice(2)
  let listening
  function stopListening() {
    if (!listening) return
    listening.then(() => api('microphone', {recording, active:false})).catch(()=>{})
    listening = null
  }
  let stream, ctx, timer, end
  busy = true
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    ctx = new AudioContext({sampleRate:16000})
    await ctx.audioWorklet.addModule('/mic.js')
    await ctx.resume()
    const source = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx,'coco-input')
    const chunks = []
    let length = 0, voiced = false, silence = 0, speechFrames = 0
    const finished = new Promise(resolve=>end=resolve)
    stopMic = end
    button.textContent = 'Finish recording'
    status.textContent = 'Listening… Pause after speaking to send.'
    node.port.onmessage = ({data}) => {
      if (length+data.length > 480000) {end();return}
      let energy = 0
      const chunk = Int16Array.from(data, sample=>{
        energy += sample*sample
        return Math.max(-1,Math.min(1,sample))*32767
      })
      chunks.push(chunk);length += chunk.length
      if (energy/data.length > 0.00005) {
        speechFrames++
        if (speechFrames >= 2) voiced = true
        silence = 0
      } else {
        speechFrames = 0
        silence += data.length
      }
      if (voiced && silence >= 32000) end()
    }
    source.connect(node);node.connect(ctx.destination)
    listening = api('microphone', {recording, active:true}).catch(()=>{})
    timer=setTimeout(end,29000)
    await finished
    stopListening()
    node.port.onmessage=null
    stream.getTracks().forEach(t=>t.stop())
    if (!voiced || !length) throw Error('No speech detected. Try speaking closer to the microphone.')
    status.textContent='Coco is preparing your reply…'
    stopMic=null;button.disabled=true
    const pcm = new Int16Array(length)
    let offset=0
    for (const part of chunks) {pcm.set(part,offset);offset+=part.length}
    // Keep a short tail for final consonants. The endpoint already heard the pause.
    const trailing = Math.max(0, silence - 4800)
    const result = await api('audio',pcm.subarray(0, Math.max(1, length - trailing)))
    if (result.review) {
      const input = document.querySelector('#chat input[name="message"]')
      input.value = result.message
      input.focus()
      notice('Did I hear you right? Check the message and tap Send, or try the microphone again.')
      return
    }
    showReply(result)
    await refresh()
  } finally {
    stopListening()
    clearTimeout(timer);stopMic=null;busy=false
    stream?.getTracks().forEach(t=>t.stop())
    if (ctx) await ctx.close()
    button.disabled=false;button.textContent='Use microphone';status.textContent=''
  }
}
document.addEventListener('click',async e=>{
  const button=e.target.closest('button')
  if (!button || (busy && !(button.dataset.action==='mic' && stopMic))) return
  try {
    const action=button.dataset.action
    if (action==='oled') document.querySelector('#oled-status').textContent=(await api('oled',{})).message
    if (action==='refresh-progress') await refresh()
    if (button.dataset.timer) {
      button.disabled=true
      try {await api('timer',{task:Number(button.dataset.timer),running:button.dataset.running==='true'}); await refresh()}
      finally {button.disabled=false}
    }
    if (action==='pair') {
      button.disabled=true
      try {
        notice('Listen to the speaker on your Pi.')
        challenge=(await api('pair',{})).challenge
      } finally {button.disabled=false}
    }
    if (action==='parent'||action==='child') {mode=action;registering=false;auth()}
    if (action==='register') {registering=!registering;auth()}
    if (action==='add') document.querySelector('#profile').showModal()
    if (action==='close') document.querySelector('#profile').close()
    if (action==='logout') {await api('logout',{});state=null;selected=null;reply=null;setup=false;registering=false;auth()}
    if (action==='mic') await record(button)
    if (button.dataset.remove) {await api('remove',{child:selected,task:Number(button.dataset.remove)});await refresh()}
  } catch (err) {notice(err.message)}
})
document.addEventListener('change',async e=>{
  if (busy) return
  if (e.target.id === 'careful-mic') {
    sessionStorage.setItem('careful-mic', String(e.target.checked))
    return
  }
  try {
    if (e.target.id==='chart-metric') {
      chartMetric=e.target.value
      document.querySelector('#progress').innerHTML=progressCard(current().progress)
    }
    if (e.target.id==='day' && e.target.value) await refresh(e.target.value)
    if (e.target.id==='child') {selected=Number(e.target.value);render()}
    if (e.target.dataset.task) {await api('done',{child:selected,task:Number(e.target.dataset.task),done:e.target.checked});await refresh()}
  } catch(err) {if (state) render();notice(err.message)}
})
document.addEventListener('submit',async e=>{
  e.preventDefault()
  if (busy) return
  const form=e.target, data=Object.fromEntries(new FormData(form)), submit=form.querySelector('button')
  busy=true;submit.disabled=true
  try {
    if (form.id==='auth') {await api(registering?'register':'login',{...data,role:mode,challenge});setup=false;registering=false;challenge=''}
    if (form.id==='newchild') selected=(await api('children',data)).id
    if (form.id==='task') await api('tasks',{...data,child:selected,day:state.day})
    if (form.id==='settings') {await api('settings',{...data,child:selected,voice:!!data.voice,paused:!!data.paused});notice('Parent controls saved.')}
    if (form.id==='chat') {submit.textContent='Preparing reply…';showReply(await api('chat',data))}
    await refresh()
  } catch(err) {
    const error=form.querySelector('.error')
    if(error) error.textContent=err.message;else notice(err.message)
  } finally {busy=false;submit.disabled=false;if(form.id==='chat') submit.textContent='Send message'}
})
async function start() {
  try {
    const options = await api('setup')
    setup=options.available
    needsPairing=options.needs_pairing
    if(!setup) {
      const res=await fetch('/api/dashboard')
      if(res.ok) {state=await res.json();selected=state.children[0]?.id;render();return}
      if(res.status!==401) throw Error('Could not load your workspace.')
    }
    registering=setup;auth()
  } catch(err) {app.textContent=err.message+' Refresh to try again.'}
}
start()

