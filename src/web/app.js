const $ = id => document.getElementById(id)
const dialog = document.querySelector('dialog')
let available
function runtimeOptions(options) {
  if (available && JSON.stringify(options)===JSON.stringify(available)) return
  available = options
  for (const id of ['create','settings']) {
    const form = $(id)
    form.querySelector('.runtime')?.remove()
    const fields = $('runtime').content.cloneNode(true)
    const profile = fields.querySelector('[name=profile]')
    const version = fields.querySelector('[name=version]')
    const extras = fields.querySelector('fieldset')
    const hint = fields.querySelector('.hint')
    for (const [value,name] of Object.entries(options.profiles)) profile.add(new Option(t(name),value))
    for (const v of options.versions) version.add(new Option(v,v))
    for (const pkg of options.packages) {
      const label = document.createElement('label')
      const box = document.createElement('input')
      box.type = 'checkbox'
      box.value = pkg
      label.append(box, ' '+pkg)
      extras.append(label)
    }
    profile.onchange = ()=>{
      extras.hidden = profile.value!=='custom'
      hint.textContent = ({
        playwright:t('Chromium downloads on first start. Run it in headless mode.'),
        selenium:t('Includes Selenium for use with the system Chromium and ChromeDriver.'),
        ffmpeg:t('The program can run ffmpeg and ffprobe.'),
        custom:t('Selected packages will be installed alongside requirements.txt.')
      })[profile.value] || ''
    }
    form.insertBefore(fields, id==='create' ? $('start').parentElement : form.firstChild)
    profile.onchange()
  }
  $('save').disabled = false
}

function runtimeData(form) {
  return {profile:form.elements.profile.value,version:form.elements.version.value,
    args:form.elements.args.value,packages:[...form.querySelectorAll('fieldset :checked')].map(el=>el.value)}
}

$('save').disabled = true
const states = {retrying:t('Waiting to retry'),running:t('Running'), starting:t('Preparing'), stopped:t('Stopped'), stopping:t('Stopping'), failed:t('Failed')}
let current, selected = [], paused = false, busy = false, previous = '', socket, activeService, historyLines = [], partial = '', view = 'console'

async function api(path, data) {
  const res = await fetch(path, {
    method: data ? 'POST' : 'GET',
    headers: {'X-PyFleet':'1'},
    body: data instanceof Blob ? data : data ? JSON.stringify(data) : undefined
  })
  if (res.status===401) expire()
  if (res.ok && res.headers.get('Content-Type')==='application/octet-stream') return res.blob()
  const result = await res.json()
  if (!res.ok) throw Error(translateMessage(result.error) || t('Could not complete the operation'))
  return result
}

function message(id, text = '') {
  $(id).hidden = !text
  $(id).textContent = text
}

function renderList(services) {
  const key = JSON.stringify([current,services.map(s=>[s.id,s.state,s.name])])
  if (previous === key) return
  previous = key
  $('list').replaceChildren(...services.map(s=>{
    const row = document.createElement('button')
    const name = document.createElement('b')
    const state = document.createElement('small')
    name.textContent = s.name
    state.className = s.state
    state.textContent = states[s.state]
    row.append(name,state)
    row.setAttribute('aria-pressed', String(current === s.id))
    row.onclick = ()=>select(s.id)
    return row
  }))
}

async function action(task) {
  if (busy) return
  busy = $('restart').disabled = $('toggle').disabled = true
  message('error')
  try { await api('/'+current+'/'+task, {}) }
  catch(e) { message('error',e.message) }
  finally { busy = false; if (activeService) controls(activeService) }
}
$('restart').onclick = ()=>action('restart')
function commandVisibility(hidden) {
  $('stdin').hidden = hidden
  $('commands').textContent = t(hidden ? 'Show input' : 'Hide input')
  $('commands').setAttribute('aria-expanded',String(!hidden))
}
let hideCommands = false
try { hideCommands = localStorage.getItem('pyfleet.hideCommands')==='true' } catch {}
commandVisibility(hideCommands)
$('commands').onclick = ()=>{
  commandVisibility(!$('stdin').hidden)
  try { localStorage.setItem('pyfleet.hideCommands',String($('stdin').hidden)) } catch {}
}
$('pause').onclick = ()=>{
  paused = !paused
  $('pause').textContent = paused ? t('Resume output') : t('Pause output')
  if (!paused) drawLogs()
}
$('add').onclick = $('upload').onclick = ()=>dialog.showModal()
$('close').onclick = ()=>dialog.close()
$('choose').onclick = ()=>$('files').click()
$('folder').onclick = ()=>$('directory').click()
$('files').onchange = $('directory').onchange = e=>{
  selected = [...e.target.files].filter(f=>!f.webkitRelativePath.split('/').some(p=>['.git','.venv','__pycache__'].includes(p)))
  const file = selected[0]
  if (!file) return message('selection',t('Select files'))
  const title = file.webkitRelativePath.split('/')[0] || file.name.replace(/\.(zip|py)$/i,'')
  if (!$('title').value) $('title').value = title.slice(0,70)
  message('selection',selected.length===1 ? file.name : selected.length+t(' files'))
}

function projectUpload(settings, files) {
  const metadata = new TextEncoder().encode(JSON.stringify({...settings,
    files:files.map(f=>({name:f.webkitRelativePath || f.name,size:f.size}))}))
  const header = new DataView(new ArrayBuffer(4))
  header.setUint32(0,metadata.length)
  return new Blob([header,metadata,...files],{type:'application/octet-stream'})
}

$('create').onsubmit = async e=>{
  e.preventDefault()
  message('warning')
  $('save').disabled = true
  $('save').textContent = t('Uploading…')
  try {
    if (!selected.length) throw Error(t('Choose files or a folder'))
    if (selected.length>1000 || selected.reduce((n,f)=>n+f.size,0)>100*1024**2) throw Error(t('Maximum 1,000 files and 100 MiB'))
    const service = await api('/services',projectUpload({...runtimeData(e.target),...await credentialData(e.target),name:$('title').value,autostart:$('auto').checked,restart:$('recover').checked,entry:$('entrypoint').value,start:$('start').checked},selected))
    dialog.close()
    e.target.reset()
    e.target.elements.profile.onchange()
    selected = []
    message('selection',t('Select up to 100 MiB'))
    select(service.id)
  } catch(err) { message('warning',err.message) }
  finally { $('save').disabled = false; $('save').textContent = t('Create service') }
}

let services = [], opened, fileVersion, original, loadId = 0
const dirty = () => view === 'editor' && $('code').value !== original
const discard = () => !dirty() || confirm(t('Discard unsaved changes?'))

function watch() {
  if (current && socket.readyState === WebSocket.OPEN)
    socket.send(JSON.stringify({type:'watch',id:current}))
}

function select(id) {
  if (current === id || !discard()) return
  current = id
  paused = false
  historyLines = []
  partial = ''
  $('pause').textContent = t('Pause output')
  $('logs').textContent = $('line').value = $('code').value = original = ''
  $('settings').reset()
  $('area').value = 'src'
  message('error')
  show('console')
  watch()
  render()
}

function controls(s) {
  const active = ['running','starting','stopping','retrying'].includes(s.state)
  const offline = socket.readyState !== WebSocket.OPEN
  $('toggle').textContent = active ? t('Stop') : t('Start')
  $('toggle').className = active ? 'stop' : ''
  $('toggle').disabled = busy || offline || s.state==='stopping'
  $('restart').hidden = s.state!=='running'
  $('restart').disabled = busy || offline
  $('toggle').onclick = ()=>action(active ? 'stop' : 'start')
  $('line').disabled = $('stdin').querySelector('button').disabled = offline || s.state!=='running'
}

function render() {
  $('summary').textContent = services.filter(s=>s.state==='running').length + t(' of ') + services.length + t(' running')
  $('workspace').hidden = !services.length
  $('empty').hidden = !!services.length
  const s = activeService = services.find(item=>item.id===current)
  if (!s) return
  renderList(services)
  $('name').textContent = s.name
  $('entry').textContent = s.entry+' · Python '+s.version+' · '+t(available.profiles[s.profile])
  $('cpu').textContent = 'CPU  ' + s.cpu + ' %'
  $('ram').textContent = 'RAM  ' + s.ram + ' MiB'
  $('time').textContent = s.state==='running' ? Math.floor(s.uptime/3600)+'h '+ Math.floor(s.uptime/60)%60+'m '+s.uptime%60+'s' : states[s.state]
  controls(s)
}

function drawLogs() {
  const pre = $('logs')
  const follow = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40
  pre.textContent = historyLines.concat(partial ? [partial] : []).join('\n') || t('Start the service to see its output.')
  if (follow) pre.scrollTop = pre.scrollHeight
}

function connect() {
  socket = new WebSocket((location.protocol==='https:' ? 'wss://' : 'ws://')+location.host+'/ws')
  socket.onopen = ()=>{
    $('connection').textContent = t('Live')
    $('connection').className = 'running'
    watch()
  }
  socket.onmessage = event=>{
    const packet = JSON.parse(event.data)
    if (packet.error) return message('error',translateMessage(packet.error))
    runtimeOptions(packet.options)
    services = packet.services
    $('version').textContent = 'Python ' + packet.options.versions.join(' / ')
    if (!current && services.length) select(services[0].id)
    else render()
    if (packet.id && packet.id===current && (packet.reset || packet.lines.length || packet.partial !== partial)) {
      partial = packet.partial
      for (const i of packet.system || []) {
        const line = packet.lines[i]
        packet.lines[i] = line.slice(0,9) + translateMessage(line.slice(9))
      }
      historyLines = (packet.reset ? [] : historyLines).concat(packet.lines).slice(-500)
      if (!paused) drawLogs()
    }
  }
  socket.onclose = async event=>{
    if (event.code===4001) return expire()
    try {
      const response = await fetch('/session',{headers:{'X-PyFleet':'1'}})
      if (response.status===401) return expire()
    } catch {}
    $('connection').textContent = t('Reconnecting…')
    $('connection').className = 'failed'
    render()
    setTimeout(connect,1500)
  }
}

$('stdin').onsubmit = e=>{
  e.preventDefault()
  if (socket.readyState !== WebSocket.OPEN) return
  socket.send(JSON.stringify({type:'stdin',id:current,line:$('line').value}))
  $('line').value = ''
}

function show(next) {
  if (next !== view && !discard()) return
  view = next
  $('migration').hidden = view!=='settings'
  $('migration').reset()
  message('migrationError')
  message('notice')
  for (const button of document.querySelectorAll('#tabs button')) {
    const chosen = button.dataset.view===view
    button.setAttribute('aria-pressed',String(chosen))
    $(button.dataset.view).hidden = !chosen
  }
  if (view==='editor') editFiles({op:'list'}, activeService.entry)
  if (view==='settings') settings(activeService)
  if (view==='console') drawLogs()
}

for (const button of document.querySelectorAll('#tabs button'))
  button.onclick = ()=>{if (button.dataset.view!==view) show(button.dataset.view)}

function settings(s) {
  const form = $('settings')
  form.elements.profile.value = s.profile
  form.elements.version.value = s.version
  form.elements.args.value = s.args
  for (const box of form.querySelectorAll('fieldset input')) box.checked = s.packages.includes(box.value)
  form.elements.profile.onchange()
  $('boot').checked = s.autostart
  $('retry').checked = s.restart
  credentials(form,s)
}

$('settings').onsubmit = async e=>{
  e.preventDefault()
  const id = current
  message('error')
  try {
    const s = await api('/'+id+'/settings',{...runtimeData(e.target),...await credentialData(e.target),autostart:$('boot').checked,restart:$('retry').checked})
    if (current!==id) return
    settings(s)
    message('notice',t('Settings saved. Runtime changes take effect on the next start.'))
  } catch(err) { message('error',err.message) }
}

async function editFiles(body, path) {
  const seq = ++loadId, id = current
  const valid = ()=>seq===loadId && current===id && view==='editor'
  const area = $('area').value
  const file = data=>api('/'+id+'/files',{...data,area})
  message('error')
  message('notice')
  $('code').disabled = $('saveFile').disabled = $('deleteFile').disabled = true
  try {
    if (body) {
      const {paths} = await file(body)
      if (!valid()) return
      $('paths').replaceChildren(...paths.map(p=>new Option(p,p)))
      if (!paths.length) {
        opened = null
        $('code').value = original = ''
        return message('notice',t('No editable code files here. Only UTF-8 source files up to 1 MiB are shown.'))
      }
      if (!paths.includes(path)) path = paths[0]
    }
    opened = $('paths').value = path
    $('deleteFile').disabled = area==='src' && path===activeService.entry
    const result = await file({op:'read',path})
    if (!valid()) return
    $('code').value = result.text
    original = $('code').value
    fileVersion = result.version
    $('code').disabled = $('saveFile').disabled = false
    if (body && body.op!=='list') message('notice',t('Project updated. Restart the service to apply changes.'))
  } catch(err) {
    if (!valid()) return
    if (opened && body && body.op!=='list') {
      $('code').disabled = $('saveFile').disabled = false
      $('deleteFile').disabled = area==='src' && opened===activeService.entry
    } else {
      $('code').value = original = ''
    }
    message('error',err.message)
  }
}
$('area').onchange = ()=>{
  if (discard()) editFiles({op:'list'},activeService.entry)
  else $('area').value = $('area').value==='storage' ? 'src' : 'storage'
}
$('paths').onchange = ()=>{
  if (discard()) editFiles(null,$('paths').value)
  else $('paths').value = opened
}
$('saveFile').onclick = ()=>editFiles({op:'write',path:opened,text:$('code').value,version:fileVersion},opened)
$('newFile').onclick = ()=>{
  if (!discard()) return
  const path = prompt(t('New file path, e.g. utils/bot.py'))
  if (path) editFiles({op:'create',path,text:''},path)
}
$('deleteFile').onclick = ()=>{
  if (confirm(t('Delete ')+opened+t(' and its changes?'))) editFiles({op:'delete',path:opened},activeService.entry)
}
$('migration').onsubmit = async e=>{
  e.preventDefault()
  const form = e.target
  const id = current
  const password = $('exportPassword').value
  if (password!==$('confirmPassword').value) return message('migrationError',t('Passwords do not match.'))
  const button = form.querySelector('button')
  button.disabled = true
  message('migrationError')
  try {
    const blob = await api('/'+id+'/export',{admin:$('adminPassword').value,password})
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = id+'.pyfleet'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),60000)
    if (current===id) form.reset()
  } catch(err) { if (current===id) message('migrationError',err.message) }
  finally { button.disabled = false }
}

function restoreMode(enabled) {
  $('create').hidden = enabled
  $('restore').hidden = !enabled
  $('restore').reset()
  message('restoreError')
}
$('importService').onclick = ()=>restoreMode(true)
$('back').onclick = ()=>restoreMode(false)
dialog.onclose = ()=>restoreMode(false)
$('restore').onsubmit = async e=>{
  e.preventDefault()
  const file = $('backup').files[0]
  if (file.size>100*1024**2+64) return message('restoreError',t('Maximum 100 MiB per project'))
  const button = e.target.querySelector(':scope > button')
  button.disabled = true
  message('restoreError')
  try {
    const service = await api('/restore',projectUpload({password:$('restorePassword').value},[file]))
    dialog.close()
    select(service.id)
  } catch(err) { message('restoreError',err.message) }
  finally { button.disabled = false }
}

function expire() {
  window.onbeforeunload = null
  location.replace('/')
}

$('logout').onclick = async ()=>{
  if (!discard()) return
  try {
    await api('/logout',{})
    expire()
  } catch { message('error',t('Could not sign out. Check your connection and try again.')) }
}

window.onbeforeunload = e=>{if (dirty()) {e.preventDefault(); e.returnValue=true}}
show('console')
connect()

function credentials(form, service={}) {
  const box = form.querySelector('.credentials')
  box.replaceChildren()
  for (const kind of ['variables','secrets']) {
    const secret = kind==='secrets'
    const section = document.createElement('div')
    section.dataset.kind = kind
    section.innerHTML = '<h3></h3><small></small><div class="entries"></div><button type="button" class="secondary"></button>'
    section.querySelector('h3').textContent = secret ? t('Secrets') : t('Environment variables')
    section.querySelector('small').textContent = secret
      ? t('Encrypted files per service in /run/secrets/. Up to 100 UTF-8 files, 64 KiB each and 1 MiB total.')
      : t('Values are encrypted. Leave saved fields blank to keep them.')
    box.append(section)
    const rows = section.querySelector('.entries')
    const add = section.querySelector('button')
    add.textContent = secret ? t('+ Add secret') : t('+ Add variable')
    function append(name='', saved=false, file=null) {
      const row = document.createElement('div')
      row.className = 'credential'
      row.innerHTML = '<input autocomplete="off"><input type="password" autocomplete="new-password"><button type="button" class="secondary"></button>'
      const [key,value,remove] = row.children
      key.placeholder = secret ? t('file_name') : t('NAME')
      key.setAttribute('aria-label',secret?t('Secret name'):t('Variable name'))
      key.value = name
      key.readOnly = saved
      remove.textContent = t('Remove')
      value.setAttribute('aria-label',secret ? t('Secret value') : t('Variable value'))
      const hasValue = saved && (secret || !service.empty_variables?.includes(name))
      value.placeholder = hasValue ? '••••••••' : t('Value')
      const status = document.createElement('span')
      status.className = 'credential-status'
      status.setAttribute('role','status')
      const toggle = document.createElement('button')
      toggle.className = 'reveal'
      toggle.type = 'button'
      const field = document.createElement('div')
      field.className = 'credential-field'
      row.insertBefore(field,remove)
      field.append(value,toggle)
      row.append(status)
      let concealTimer
      function visibility(visible) {
        clearTimeout(concealTimer)
        if (visible) concealTimer = setTimeout(()=>visibility(false),30000)
        value.type = visible ? 'text' : 'password'
        toggle.textContent = visible ? t('Hide') : t('Show')
        toggle.setAttribute('aria-label',visible ? t('Hide value') : t('Show value'))
        toggle.setAttribute('aria-pressed',String(visible))
      }
      function refresh() {
        toggle.hidden = !value.value || !!file || value.disabled
        if (toggle.hidden) visibility(false)
        status.classList.toggle('stored',hasValue && !value.value && !value.disabled)
        status.textContent = value.disabled ? t('Will be removed') : file ? t('File selected') :
          value.value ? t('New value') : hasValue ? '✓ '+t('Saved') : t('Empty')
      }
      toggle.onclick = ()=>visibility(value.type === 'password')
      field.addEventListener('focusout',event=>{
        if (!field.contains(event.relatedTarget)) visibility(false)
      })
      value.oninput = refresh
      visibility(false)
      refresh()
      if (file) {
        value.placeholder = file.name
        value.readOnly = true
        row.file = file
      }
      remove.onclick = ()=>{
        visibility(false)
        if (!saved) return row.remove()
        value.disabled = !value.disabled
        remove.textContent = value.disabled ? t('Undo') : t('Remove')
        row.classList.toggle('removed',value.disabled)
        refresh()
      }
      rows.append(row)
      return key
    }
    for (const name of service[kind] || []) append(name,true)
    add.onclick = ()=>append().focus()
    if (secret) {
      const files = document.createElement('input')
      files.type = 'file'
      files.multiple = true
      files.hidden = true
      const upload = add.cloneNode()
      upload.textContent = t('Import files')
      upload.onclick = ()=>files.click()
      files.onchange = ()=>{
        for (const file of files.files) append(file.name.replace(/\.txt$/i,''),false,file)
        files.value = ''
      }
      section.append(files,upload)
    }
  }
}
async function credentialData(form) {
  const result = {}
  for (const section of form.querySelectorAll('.credentials [data-kind]')) {
    const entries = result[section.dataset.kind] = Object.create(null)
    const names = new Set()
    for (const row of section.querySelectorAll('.credential')) {
      const [key,value] = row.querySelectorAll('input')
      const name = key.value.trim()
      if (!name && !value.value && !row.file) continue
      if (!name) throw Error(t('A variable or secret name is missing'))
      if (value.disabled) { entries[name] = null; continue }
      if (names.has(name)) throw Error(t('Duplicate name: ')+name)
      names.add(name)
      if (key.readOnly && !value.value) continue
      if (row.file && row.file.size>65536) throw Error(t('File exceeds 64 KiB: ')+name)
      entries[name] = row.file ? new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await row.file.arrayBuffer()) : value.value
    }
  }
  return result
}
credentials($('create'))
dialog.addEventListener('close',()=>credentials($('create')))
