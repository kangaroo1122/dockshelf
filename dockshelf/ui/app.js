'use strict'
const $ = id => document.getElementById(id)
const symbols = {
  cloud:'<path d="M6 19a5 5 0 0 1-.6-10A7 7 0 0 1 19 10a4.5 4.5 0 0 1-.5 9H6Z"/>',
  upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
  pull:'<path d="M5 16a4.5 4.5 0 0 1 .4-8.8A7 7 0 0 1 18.8 8a4.1 4.1 0 0 1 .2 8M12 10v11m-4-4 4 4 4-4"/>',
  fullscreen:'<path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5"/>',
  settings:'<path d="m9.4 3 .5-1h4.2l.7 2.4 2.1 1.2 2.4-.5 2.1 3.6-1.7 1.8v3l1.7 1.8-2.1 3.6-2.4-.5-2.1 1.2-.7 2.4H9.9l-.7-2.4-2.1-1.2-2.4.5-2.1-3.6 1.7-1.8v-3L2.6 8.7l2.1-3.6 2.4.5 2.1-1.2Z"/><circle cx="12" cy="12" r="3.5"/>',
  history:'<path d="M3.3 9A9 9 0 1 1 4 16M3 4v5h5M12 7v5l3 2"/>',
  layers:'<path d="M2 7 12 2l10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  disk:'<path d="M2 13 5 4h14l3 9v5a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM2 13h20M6 16.5h.1M10 16.5h.1"/>',
  box:'<path d="m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5"/>',
  refresh:'<path d="M20.5 10a8.7 8.7 0 0 0-15-4l-2 2m0-5v5h5M3.5 14a8.7 8.7 0 0 0 15 4l2-2m0 5v-5h-5"/>',
  search:'<circle cx="10.5" cy="10.5" r="7.5"/><path d="m16 16 5 5"/>',
  trash:'<path d="M3 6h18M9 6V3h6v3M5.5 6l1 14a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1l1-14M10 10v7M14 10v7"/>',
  export:'<path d="M16 19v1a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h7l5 5v2M11 3v5h5M9 15h13m-4-4 4 4-4 4"/>',
  import:'<path d="M12 15V3M7 8l5-5 5 5M4 14v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5"/>',
  broom:'<path d="m21 3-8 8m-2.5-3 6 6-2 2.5-7-7ZM8 10c-2 2-3.8 3-6 3 1 4 5 8 10 9 0-3 1-5 2.5-6M6 18l2-2"/>',
  copy:'<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v9a1 1 0 0 0 1 1h1"/>',
  folder:'<path d="M3 5a1 1 0 0 1 1-1h6l2.5 3H20a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1ZM4 10h16"/>',
  sort:'<path d="m8 9 4-4 4 4m-8 6 4 4 4-4"/>',up:'<path d="m6 15 6-6 6 6"/>',
  down:'<path d="m6 9 6 6 6-6"/>',left:'<path d="m15 6-6 6 6 6"/>',right:'<path d="m9 6 6 6-6 6"/>',
  x:'<path d="m6 6 12 12M6 18 18 6"/>', check:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  error:'<circle cx="12" cy="12" r="9"/><path d="M12 7v6m0 4v.1"/>',
  loading:'<path d="M21 12a9 9 0 1 1-9-9"/>'
}
function icon(name, style = '') {
  return '<svg class="icon '+style+'" aria-hidden="true" viewBox="0 0 24 24">'+symbols[name]+'</svg>'
}
for (const node of document.querySelectorAll('[data-icon]')) {
  node.insertAdjacentHTML('afterbegin',icon(node.dataset.icon))
  if (node.title && !node.textContent) node.setAttribute('aria-label', node.title)
}
function escapeText(text) {
  const node = document.createElement('span')
  node.textContent = text
  return node.innerHTML.replaceAll('"','&quot;').replaceAll("'",'&#39;')
}

let sequence = 0
const pending = new Map()
window.onResult = (id, response) => {
  pending.get(id)?.(response)
  pending.delete(id)
}
const bridge = window.webkit?.messageHandlers?.dockshelf
async function call(action, data = {}) {
  const response = bridge ? await new Promise(resolve => {
    const token = ++sequence
    pending.set(token,resolve)
    bridge.postMessage(JSON.stringify([token, action, data]))
  }) : await window.pywebview.api.request(action, data)
  if (response.error) throw new Error(response.error)
  return response.value
}

let toastTimer
function toast(text, fail=false) {
  clearTimeout(toastTimer)
  $('toast').classList.toggle('fail', fail)
  $('toast').innerHTML = icon(fail ? 'error' : 'check')+escapeText(text)
  $('toast').hidden = false
  toastTimer = setTimeout(() => $('toast').hidden = true, fail ? 5500 : 2600)
}
window.waitForTask = () => {
  if ($('modal').open) showError('当前任务仍在执行，完成后即可关闭。')
  else toast('请等待当前操作完成。',true)
}

let list = [], filtered = [], chosen = new Set(), prefs, home, version
let busy = false, ready = false, pageIndex = 0, sortKey = 'timestamp', ascending = false
const pageSize = 50
const stripID = item => item.id.replace(/^sha256:/,'')
const nameOf = item => item.ref === item.id ? stripID(item).slice(0,12) : item.ref
const unique = items => Array.from(new Map(items.map(item => [item.id, item])).values())
const dangling = () => unique(list.filter(item => item.dangling))
function size(bytes, large=false) {
  let unit = 0
  while(bytes >= 1000 && unit < 6) { bytes /= 1000; unit++ }
  const label = ['B','KB','MB','GB','TB','PB','EB'][unit]
  return Number(bytes.toFixed(bytes >= 100 ? 1 : 2))+(large ? '<small>'+label+'</small>' : ' '+label)
}
function actions() {
  const count = filtered.filter(item => chosen.has(item.key)).length
  $('all').disabled = busy || !filtered.length
  $('all').checked = count > 0 && count === filtered.length
  $('all').indeterminate = count > 0 && count < filtered.length
  $('selected').textContent = chosen.size
  $('count').textContent = '共 '+filtered.length+' 项'
  $('reset').hidden = !chosen.size
  $('remove').disabled = $('export').disabled = busy || !chosen.size
  $('source').disabled = $('manage').disabled = $('range').disabled = $('moreRemote').disabled = $('clearRange').disabled = busy
  $('push').disabled = $('pull').disabled = $('copyRemote').disabled = busy || !chosen.size
  $('import').disabled = busy || (isRemote() ? !activeProfile()?.writable : !ready)
  $('prune').disabled = busy || !ready || !dangling().length
  $('prune').title = dangling().length ? '清理未被容器使用的悬空镜像' : '当前没有悬空镜像'
  $('oldToggle').disabled = !ready || busy
  $('groups').inert = busy
  $('refresh').disabled = $('settings').disabled = busy
  $('refresh').querySelector('svg').classList.toggle('spin', busy)
  document.body.classList.toggle('busy',busy)
}
function empty(symbol, head, note='', button='', fn=null) {
  $('empty').hidden = false
  $('empty').classList.toggle('loading',symbol==='loading')
  $('empty').innerHTML = icon(symbol)+'<h2>'+escapeText(head)+'</h2><p>'+escapeText(note)+'</p>'
  if(button) {
    const btn = document.createElement('button')
    btn.textContent = button
    btn.onclick = fn
    $('empty').append(btn)
  }
}
function littleButton(action, symbol, title, style='') {
  return '<button class="small '+style+'" data-action="'+action+'" title="'+title+'" aria-label="'+title+'">'+icon(symbol)+'</button>'
}
function row(item,index) {
  const checked = chosen.has(item.key)
  const id = stripID(item)
  const name = escapeText(item.repo || '未命名镜像')
  const visible = isRemote() && item.platforms.length>3 ? item.platforms.slice(0,2) : item.platforms
  const extra = visible.length<item.platforms.length ? '<button class="link more-platforms" data-action="details">另 '+(item.platforms.length-visible.length)+' 个平台</button>' : ''
  const tag = item.tag ? escapeText(item.tag) : item.dangling ? '悬空' : '无标签'
  const old = item.newerTag ? `<span class="old-badge" title="同仓库较新标签 ${escapeText(item.newerTag)} · ${escapeText(item.newerCreated)}">旧版</span>` : ''
  return `<tr data-index="${index}" class="${checked ? 'checked' : ''}">
    <td><input aria-label="选择 ${escapeText(nameOf(item))}" type="checkbox" ${checked ? 'checked' : ''}></td>
    <td><div class="image" title="${escapeText(item.ref)}">${icon('box')}<span>${name}</span></div></td>
    <td><div class="tag-pair"><span class="badge clip ${item.tag ? '' : 'untagged'}" title="${tag}">${tag}</span>${old}</div></td>
    <td class="platforms" title="${escapeText(item.platform)}">${visible.map(name => '<span>'+escapeText(name)+'</span>').join('') || '未知'}${extra}</td>
    <td>${isRemote() ? remoteStatus(item) : `<div class="hash" title="${escapeText(item.id)}">${escapeText(id.slice(0,12))}${littleButton('copy','copy','复制完整镜像 ID')}</div>`}</td>
    <td>${size(item.size)}</td><td class="created" title="${escapeText(item.created)}">${escapeText(item.created)}${item.pushed ? '<small class="pushed" title="推送时间">推送 '+escapeText(item.pushed)+'</small>' : ''}</td>
    <td><div class="row-actions">${littleButton('export','export','导出为 TAR 文件')}${isRemote() ? littleButton('pull','pull','拉取到本机 Docker') : littleButton('remove','trash','删除镜像','delete')}</div></td>
  </tr>`
}
// Compute counts after search and status filters, before applying the chosen group.
let selectedGroup = '', groupCounts = []
const groupDescriptions = {
  smart:'按项目路径归组。常见的独立镜像按用途归组，其他镜像按共同前缀或名称归组。',
  prefix:'同一项目中名称以相同字段开头的镜像归为一组。以短横线、点或下划线分隔。',
  registry:'按镜像名称中的仓库地址归组。未指定地址的镜像归入 docker.io。',
  repo:'完整镜像名称相同的所有标签归为一组。',
  platform:'按镜像的操作系统、架构和变体归组。多平台镜像会出现在对应的每个组中。'
}
const groupOrder = new Intl.Collator('zh-CN', {numeric:true})
function groupButton([name,count]) {
  const selected = name === selectedGroup
  const title = name || '全部'
  return '<button class="group" data-name="'+escapeText(name)+'" title="'+escapeText(title)+' · '+count+
    ' 项" aria-pressed="'+selected+'"><span class="clip">'+escapeText(title)+'</span><b>'+count+'</b></button>'
}
function renderShortcuts() {
  if($('groups').hidden || !groupCounts.length) return
  const capacity = Math.max(2,Math.min(10,Math.floor(($('groupList').clientWidth-75)/118)))
  const visible = groupCounts.slice(1,capacity+1)
  if(selectedGroup && !visible.some(([key]) => key === selectedGroup)) {
    visible[visible.length-1] = groupCounts.find(([key]) => key === selectedGroup)
  }
  $('groupList').innerHTML = [groupCounts[0], ...visible].map(groupButton).join('')
  const more = groupCounts.length-visible.length-1
  $('browseLabel').textContent = more ? '更多分组 (+'+more+')' : '查找分组'
}
function groupRows(matches) {
  $('groups').hidden = !ready || !list.length
  if($('groups').hidden) return matches
  const mode = $('groupMode').value
  const groupsOf = item => mode === 'platform'
    ? (item.platforms.length ? item.platforms : ['未知'])
    : [item.groups[mode] || (item.dangling ? '悬空镜像' : '未命名镜像')]
  const counts = new Map()
  for(const item of list) {
    for(const key of groupsOf(item)) counts.set(key,0)
  }
  if(!counts.has(selectedGroup)) selectedGroup = ''
  for(const item of matches) {
    for(const key of groupsOf(item)) counts.set(key,counts.get(key)+1)
  }
  groupCounts = [['',matches.length], ...Array.from(counts).sort(
    ([a,x],[b,y]) => y-x || groupOrder.compare(a,b))]
  $('groupMode').title = groupDescriptions[mode]
  renderShortcuts()
  return selectedGroup ? matches.filter(item => groupsOf(item).includes(selectedGroup)) : matches
}
function pickGroup(event) {
  const button = event.target.closest('button[data-name]')
  if(!button || busy) return
  if($('groupPicker').open) $('groupPicker').close()
  selectedGroup = button.dataset.name
  $('search').oninput()
}
$('groupList').onclick = $('groupOptions').onclick = pickGroup
$('groupMode').onchange = () => {
  selectedGroup = ''
  $('search').oninput()
}
$('groupQuery').oninput = () => {
  const query = $('groupQuery').value.trim().toLowerCase()
  const options = groupCounts.filter(([name]) => (name || '全部').toLowerCase().includes(query))
  $('groupOptions').innerHTML = options.map(groupButton).join('') || '<p>没有匹配的分组</p>'
  $('groupOptions').scrollTop = 0
}
$('groupQuery').onkeydown = event => {
  if(event.key === 'Enter' && !event.isComposing) {
    event.preventDefault()
    $('groupOptions').querySelector('button')?.click()
  }
}
$('closeGroups').onclick = () => $('groupPicker').close()
$('browseGroups').onclick = () => {
  if(busy || $('groups').hidden) return
  $('groupTitle').textContent = $('groupMode').selectedOptions[0].textContent+' · '+(groupCounts.length-1)+' 组'
  $('groupHint').textContent = groupDescriptions[$('groupMode').value]+' 数量随搜索和筛选变化。'
  $('groupQuery').value = ''
  $('groupQuery').oninput()
  $('groupPicker').showModal()
  $('groupQuery').focus()
}
new ResizeObserver(renderShortcuts).observe($('groupList'))

function render() {
  const words = $('search').value.toLowerCase().trim().split(/\s+/)
  const filter = $('filter').value
  $('oldToggle').setAttribute('aria-pressed', String(filter === 'older'))
  $('oldNote').hidden = filter !== 'older' || !ready
  const matches = list.filter(item => {
    if (filter === 'older' && !item.newerTag) return false
    if (filter==='dangling' && !item.dangling || filter==='tagged' && !item.tag) return false
    if(filter.startsWith('status-') && item.status!==filter.slice(7)) return false
    const text = (item.ref+' '+item.id+' '+item.platform+' '+(item.status||'')).toLowerCase()
    return words.every(word => text.includes(word))
  })
  filtered = groupRows(matches)
  $('showAll').textContent = selectedGroup ? '取消旧版筛选' : '全部镜像'
  filtered.sort((a,b) => (ascending ? 1 : -1)*(sortKey==='size' || sortKey==='timestamp'
    ? a[sortKey]-b[sortKey] : a[sortKey].localeCompare(b[sortKey], 'zh-CN', {numeric:true})))
  for(const btn of document.querySelectorAll('[data-sort]')) {
    const active = btn.dataset.sort === sortKey
    btn.querySelector('svg')?.remove()
    btn.insertAdjacentHTML('beforeend',active ? icon(ascending ? 'up' : 'down','active') : icon('sort'))
    btn.parentElement.setAttribute('aria-sort',active ? (ascending ? 'ascending':'descending'):'none')
  }
  $('clear').hidden = !$('search').value
  document.querySelector('kbd').hidden = !$('clear').hidden
  const pages = Math.ceil(filtered.length/pageSize)
  pageIndex = Math.max(0,Math.min(pageIndex,pages-1))
  $('pages').hidden = pages < 2
  $('page').textContent = (pageIndex+1)+' / '+pages
  $('prev').disabled = !pageIndex
  $('next').disabled = pageIndex>=pages-1
  const start = pageIndex*pageSize
  $('images').innerHTML = filtered.slice(start,start+pageSize).map((x,i) => row(x,i+start)).join('')
  document.querySelector('.viewport').scrollTop = 0
  if(ready) {
    $('empty').hidden = true
    if(!list.length && isRemote()) empty('cloud','当前范围内没有镜像', '可调整查找范围、加载更多标签或选择其他仓库。', activeProfile()?.writable ? '导入 TAR' : '', importDialog)
    else if(!list.length) empty('box','还没有本地镜像','可以从本地归档导入，也可以拉取或构建镜像后刷新。','导入镜像',importDialog)
    else if(!filtered.length && selectedGroup) {
      empty('folder','当前分组没有匹配的镜像','请切换分组或调整搜索和筛选条件。','重置筛选',resetFilters)
    }
    else if(filter === 'older' && !filtered.length && !$('search').value.trim()) {
      empty('history','没有旧版标签','同一仓库下有创建时间更早的镜像时，对应标签会显示在这里。')
    }
    else if(!filtered.length) empty('search','没有找到匹配的镜像','','重置筛选',resetFilters)
  }
  actions()
}

function resetFilters() {
  selectedGroup = ''
  $('filter').value = 'all'
  $('search').value = ''
  $('search').oninput()
}
async function refresh(more=false) {
  more = more === true
  if (busy) return
  busy = true
  ready = false
  list = []
  chosen.clear()
  render()
  if(isRemote()) empty('loading','正在读取远程标签与平台…','','停止加载',event=>{
    event.target.disabled=true
    event.target.textContent='正在停止…'
    call('cancelBrowse').catch(e=>toast(e.message,true))
  })
  else empty('loading','正在读取本地镜像…')
  try {
    const data = isRemote() ? await call(more ? 'remoteMore' : 'remoteList',{id:$('source').value,query:rangeQuery}) : await call('list')
    if(isRemote()) showRange(data)
    list = data.images.map(item => ({...item, platform:item.platforms.join(', ') || '未知'}))
    ready = true
    const images = unique(list)
    $('total').textContent = images.length
    $('size').innerHTML = size(images.reduce((sum,item) => sum+item.size,0),true)
    $('dangling').textContent = isRemote() ? list.filter(x=>x.status==='已同步').length : dangling().length
    $('oldCount').textContent = list.filter(item => item.newerTag).length
    $('connection').className = 'online'
    $('connection').title = data.context+' · '+data.host
    $('connection').lastElementChild.textContent = isRemote() ? '仓库已连接' : 'Docker 已连接'
    $('updated').textContent = '更新于 '+new Date().toTimeString().slice(0,8)
  } catch(e) {
    $('connection').className = 'offline'
    $('connection').lastElementChild.textContent = isRemote() ? '仓库未连接' : 'Docker 未连接'
    $('connection').title = $('updated').textContent = ''
    $('total').textContent = $('size').textContent = $('dangling').textContent = $('oldCount').textContent = '—'
    if(isRemote()) showRange({errors:[],repositories:0})
    if(isRemote() && e.message==='已停止加载。') empty('cloud','已停止加载','可以切换仓库或缩小查找范围。','重新加载',refresh)
    else empty('error','未能读取镜像',e.message,'重新连接',refresh)
  } finally {
    busy = false
    render()
  }
}
function select(key, value) {
  if(value) chosen.add(key)
  else chosen.delete(key)
}
function selectFiltered(value) {
  filtered.forEach(item => select(item.key,value))
  selectionChanged()
}
function selectionChanged() {
  for(const tr of $('images').rows) {
    const checked = chosen.has(filtered[tr.dataset.index].key)
    tr.classList.toggle('checked',checked)
    tr.querySelector('input').checked = checked
  }
  actions()
}
async function copyId(id) {
  try {
    if(navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(id)
      toast('已复制完整镜像 ID')
      return
    }
  } catch {}
  const input = document.createElement('textarea')
  input.value = id
  document.body.append(input)
  input.select()
  const success = document.execCommand('copy')
  input.remove()
  toast(success ? '已复制完整镜像 ID':'无法使用剪贴板',!success)
}
$('images').onclick = event => {
  const tr = event.target.closest('tr')
  if(!tr || busy) return
  const item = filtered[tr.dataset.index]
  const action = event.target.closest('button')?.dataset.action
  if(action === 'copy') return copyId(item.id)
  if(action==='details') return remoteDetails(item)
  if(action==='pull') return transferDialog('pull',[item])
  if(action) return operate(action,[item])
  if(event.target.closest('.hash')) return
  select(item.key,!chosen.has(item.key))
  selectionChanged()
}
$('all').onchange = () => selectFiltered($('all').checked)
$('reset').onclick = () => { chosen.clear(); selectionChanged() }
$('search').oninput = $('filter').onchange = () => {
  pageIndex = 0
  chosen.clear()
  render()
}
$('oldToggle').onclick = $('showAll').onclick = () => {
  $('filter').value = $('filter').value === 'older' ? 'all' : 'older'
  $('filter').onchange()
}
$('clear').onclick = () => { $('search').value = ''; $('search').oninput(); $('search').focus() }
$('prev').onclick = () => { pageIndex--; render() }
$('next').onclick = () => { pageIndex++; render() }
for(const btn of document.querySelectorAll('[data-sort]')) btn.onclick = () => {
  ascending = sortKey === btn.dataset.sort ? !ascending : !['size','timestamp'].includes(btn.dataset.sort)
  sortKey = btn.dataset.sort
  pageIndex = 0
  render()
}
$('refresh').onclick = refresh
$('import').onclick = importDialog
$('fullscreen').onclick = () => call('toggleFullscreen').catch(e => toast(e.message,true))
$('prune').onclick = () => operate('prune',dangling())
for(const key of ['remove','export']) {
  $(key).onclick = () => operate(key,filtered.filter(item => chosen.has(item.key)))
}
document.onkeydown = event => {
  if($('groupPicker').open) return
  if(event.key === 'F11' && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault()
    if(!event.repeat) $('fullscreen').click()
    return
  }
  if($('modal').open || busy) return
  if(event.key==='Escape' && $('search').value) $('clear').click()
  if(!event.ctrlKey && !event.metaKey) return
  const key = event.key.toLowerCase()
  if(key==='k' || key==='f') {
    event.preventDefault()
    $('search').focus()
    $('search').select()
  } else if(key==='g') {
    event.preventDefault()
    $('browseGroups').click()
  } else if(key==='o') {
    event.preventDefault()
    $('import').click()
  } else if(key==='r') {
    event.preventDefault()
    refresh()
  } else if(key==='a' && document.activeElement !== $('search')) {
    event.preventDefault()
    selectFiltered(true)
  }
}
const modal = $('modal')
let locked = false
function showError(message='') {
  $('error').hidden = !message
  $('error').textContent = message
}
function lock(value) {
  locked = value
  $('close').disabled = $('cancel').disabled = $('confirm').disabled = value
}
function dialog(title, html, label, fn, danger=false) {
  $('toast').hidden = true
  $('dialog-title').textContent = title
  $('content').innerHTML = html
  if(modal.open) modal.scrollTop=0
  $('confirm').className = danger ? 'destructive' : 'primary'
  $('confirm').textContent = label
  $('cancel').hidden = !fn
  $('cancel').textContent = '取消'
  $('cancel').onclick = () => modal.close()
  showError()
  lock(false)
  $('confirm').onclick = async () => {
    if(locked) return
    if(!fn) return modal.close()
    showError()
    lock(true)
    try { await fn() }
    catch(e) { showError(e.message) }
    finally { lock(false) }
  }
  if(!modal.open) modal.showModal()
  $('close').focus()
}
$('close').onclick = () => { if (!locked) modal.close() }
modal.oncancel = event => { if(locked) event.preventDefault() }

function pathInput(isSettings) {
  return `<label class="title" for="folder">${isSettings ? '默认导出目录' : '导出到'}</label>
    <div class="path"><input id="folder" value="${escapeText(prefs.folder)}" autocomplete="off" spellcheck="false">
    <button id="browse">${icon('folder')}选择目录</button></div>`
}
function bindBrowse(after) {
  $('browse').onclick = async () => {
    const folder = $('folder')
    try {
      lock(true)
      const result = await call('choose',{folder:folder.value})
      if(result) folder.value = result
    } catch(e) { showError(e.message) }
    finally { lock(false) }
    if(after) after()
  }
}
let updateInfo, updateError = '', checkingUpdates = false
async function openRelease(asset) {
  try { await call('openRelease',asset ? {asset} : {}) }
  catch(e) { showError(e.message) }
}
function renderUpdate() {
  const available = updateInfo?.available
  const settings = $('settings')
  settings.classList.toggle('has-update',!!available)
  settings.title = available ? '发现新版 '+updateInfo.latest : ''
  settings.setAttribute('aria-label',available ? '设置，'+settings.title : '设置')
  const check = $('checkUpdate')
  if(!check) return
  check.disabled = checkingUpdates
  check.textContent = checkingUpdates ? '检查中…' : '检查更新'
  const status = $('updateStatus')
  status.replaceChildren()
  status.hidden = checkingUpdates || !(updateError || updateInfo)
  if(status.hidden) return
  if(updateError) status.textContent = updateError
  else if(!available) status.textContent = updateInfo.latest==='v'+version ? '已是最新版本' : '当前版本高于 GitHub 最新正式版 '+updateInfo.latest
  else {
    const {latest,assets,target} = updateInfo
    const label = document.createElement('strong')
    label.textContent = '发现新版 '+latest
    status.append(label)
    if(!assets.length) {
      status.append('暂无匹配的安装包，请查看 GitHub 发布页。')
      return
    }
    label.textContent += ' · '+target.split('-')[1].toUpperCase()
    for(const name of assets) {
      const link = document.createElement('button')
      link.className = 'link'
      link.textContent = '下载 '+(name.endsWith('.tar.gz') ? 'TAR.GZ' : name.split('.').pop().toUpperCase())
      link.title = '在浏览器中下载 '+name+'，下载后请手动安装'
      link.onclick = () => openRelease(name)
      status.append(link)
    }
  }
}
async function checkUpdates(automatic=false) {
  if(checkingUpdates) return
  checkingUpdates = true
  updateError = ''
  renderUpdate()
  try { updateInfo = await call('checkUpdate',{automatic}) }
  catch(e) { updateError = e.message }
  finally {
    checkingUpdates = false
    renderUpdate()
  }
}
$('settings').onclick = () => {
  dialog('设置',`
    <section class="updates">
      <div><strong>镜仓 DockShelf · v${escapeText(version)}</strong>
        <button class="link" id="releasePage">GitHub 发布页</button>
        <button id="checkUpdate">检查更新</button>
      </div>
      <label><input id="autoCheckUpdates" type="checkbox">启动时自动检查更新（每天一次）</label>
      <div id="updateStatus" role="status" hidden></div>
    </section>
    ${pathInput(true)}
    <p class="hint">导出时可以临时更换目录。<button class="link" id="default">恢复为用户目录</button></p>
    <label class="title">文件重名时</label>
    <label class="option"><input name="mode" type="radio" value="overwrite"><span>覆盖原文件<small>导出成功后替换同名文件，例如 nginx.tar。</small></span></label>
    <label class="option"><input name="mode" type="radio" value="number"><span>自动编号<small>保留原文件，依次保存为 nginx (1).tar、nginx (2).tar。</small></span></label>
    <label class="title" for="defaultPlatform">远程拉取与导出的默认平台</label>
    <select id="defaultPlatform"></select>
    <p class="hint">自动选择时优先匹配 Docker 引擎。每次传输前可单独调整。</p>`, '保存设置', async () => {
      prefs = await call('saveSettings',{folder:$('folder').value, platform:$('defaultPlatform').value,
        autoCheckUpdates:$('autoCheckUpdates').checked, mode:document.querySelector('input[name=mode]:checked').value})
      modal.close()
      toast('设置已保存')
    })
  document.querySelector('input[value="'+prefs.mode+'"]').checked = true
  for(const platform of defaultPlatforms) $('defaultPlatform').add(new Option(platform || '自动选择',platform))
  $('defaultPlatform').value=prefs.platform || ''
  $('autoCheckUpdates').checked = prefs.autoCheckUpdates!==false
  $('checkUpdate').onclick = () => checkUpdates()
  $('releasePage').onclick = () => openRelease()
  renderUpdate()
  $('default').onclick = () => { $('folder').value = home }
  bindBrowse()
}
let previewTimer
function exportDialog(items) {
  let plan, revision = 0
  const keys = items.map(item => item.key)
  function preview(delay=0) {
    const target = $('preview')
    const generation = ++revision
    clearTimeout(previewTimer)
    $('confirm').disabled = true
    target.textContent = '正在检查文件名…'
    showError()
    previewTimer = setTimeout(async () => {
      if(!target.isConnected) return
      try {
        const entries = await call(isRemote()?'remotePreview':'preview',{keys,folder:$('folder').value})
        if(!target.isConnected || generation !== revision) return
        plan = entries
        const count = entries.filter(x => x.replace).length
        target.innerHTML = '<div class="files">'+entries.map((entry,i) =>
          '<div class="file">'+escapeText(nameOf(items[i]))+(isRemote()?platformSelect(items[i],i):'')+'<strong>'+escapeText(entry.name)+
          (entry.replace ? '<em>将覆盖</em>' : entry.numbered ? '<em>已编号</em>' : '')+
          '</strong></div>').join('')+'</div>'+
          (count ? '<div class="notice">将覆盖 '+count+' 个同名文件。可在设置中改为自动编号。</div>' : '')+
          (entries.some(x=>x.numbered) && prefs.mode==='overwrite' ? '<p class="hint">同批重名或无法覆盖的文件会自动编号。</p>':'')
        $('confirm').disabled = false
        $('confirm').textContent = count ? '覆盖并导出' : '开始导出'
      } catch(e) {
        if(target.isConnected && generation===revision) {
          target.textContent = ''
          showError(e.message)
        }
      }
    },delay)
  }
  dialog('导出镜像 · '+items.length+' 项',pathInput(false)+
    '<p class="hint">每项导出为单独的 .tar 文件，重名时'+(prefs.mode==='overwrite'?'覆盖原文件':'自动编号')+'。</p><div id="preview"></div>',
    '开始导出',() => run(isRemote()?'remoteExport':'export',{keys,folder:$('folder').value,plan,
      platforms:isRemote()?items.map((_,i)=>$('platform'+i).value):[]}))
  bindBrowse(preview)
  $('folder').oninput = () => preview(210)
  preview()
}
async function importDialog() {
  if(busy) return
  if(isRemote()) return transferDialog('import',[])
  if(!ready) return
  busy = true
  actions()
  try {
    const count = await call('chooseArchives',{folder:prefs.folder})
    if(!count) return
    dialog('读取镜像归档','<p>正在检查 '+count+' 个文件…</p>','请稍候')
    lock(true)
    const entries = await call('importPreview')
    const details = entries.map(entry => {
      const tags = entry.tags.map(tag => '<div>'+escapeText(tag)+
        (entry.conflicts.includes(tag) ? '<em>标签重复</em>' : '')+'</div>').join('')
      return '<div class="file"><strong title="'+escapeText(entry.path)+'">'+escapeText(entry.name)+
        ' · '+size(entry.size)+'</strong>'+(tags || '标签将在导入后显示')+'</div>'
    }).join('')
    dialog('导入镜像 · '+entries.length+' 个文件',
      '<p>将按以下顺序导入本机 Docker。</p><div class="files">'+details+
      '</div><div class="notice">请只导入可信的归档。同名标签会指向后导入的镜像。</div>',
      '确认导入',() => run('import',{}))
  } catch(e) {
    dialog('无法读取归档','<p>'+escapeText(e.message)+'</p>','关闭')
  } finally {
    busy = false
    actions()
  }
}
function operate(action, items) {
  if(isRemote() && action!=='export') return
  if(!items.length || busy) return
  if(action==='export') return exportDialog(items)
  const prune = action==='prune'
  const title = prune ? '清理悬空镜像' : '删除镜像'
  const note = prune ? '将清理全部未被容器使用的悬空镜像，忽略当前搜索和筛选条件。'
    : '将移除以下镜像引用。其他标签会保留，没有剩余引用时将删除镜像。不会强制删除。'
  const details = items.map(item => {
    const newer = item.newerTag ? '<div class="comparison">同仓库较新标签 '+escapeText(item.newerTag)+' · '+escapeText(item.newerCreated)+'</div>' : ''
    return '<div class="file"><strong>'+escapeText(nameOf(item))+'</strong>'+
      size(item.size)+' · 创建时间 '+escapeText(item.created)+newer+'</div>'
  }).join('')
  dialog(title+' · '+items.length+' 项','<p>'+note+'</p><div class="files">'+details+
    '</div><div class="notice">此操作无法撤销，请确认已备份需要的镜像。</div>',
    prune ? '确认清理' : '确认删除',() => run(action,{keys:items.map(item=>item.key)}),true)
}
window.onProgress = data => {
  if(!$('progress') || !modal.open) {
    if(isRemote() && busy && $('empty').querySelector('p')) $('empty').querySelector('p').textContent = data.index+' / '+data.count+'　'+data.ref
    return
  }
  $('progress').max = data.count
  $('progress').value = data.index
  $('status').textContent = data.index+' / '+data.count+'　'+data.ref
}
async function run(action, data) {
  const verb = {import:'导入',export:'导出',remoteExport:'导出',remove:'删除',prune:'清理'}[action] || data.verb
  $('dialog-title').textContent = '正在'+verb+'…'
  $('content').innerHTML = '<progress id="progress"></progress><p id="status">正在检查镜像…</p>'
  $('confirm').textContent = '请稍候'
  $('cancel').hidden = true
  let result
  try { result = await call(action,data) }
  catch(e) {
    dialog(verb+'失败','<p>'+escapeText(e.message)+'</p>','关闭')
    await refresh()
    return
  }
  if(action==='transferRun' && data.verb==='导入' && result.some(row=>!row.error && !row.skipped)) {
    rangeQuery = selectedGroup = $('search').value = ''
    $('filter').value = 'all'
    pageIndex=0
  }
  if(action==='import' && result.some(row => !row.error)) {
    selectedGroup = ''
    $('search').value = ''
    $('filter').value = 'all'
    pageIndex = 0
  }
  if(action!=='export' && action!=='remoteExport') await refresh()
  if(action==='prune') {
    modal.close()
    toast('清理完成'+(result ? '，已释放 '+result : ''))
    return
  }
  const failed = result.filter(row => row.error)
  const skipped = result.filter(row=>row.skipped).length
  const success = result.length-failed.length-skipped
  if(!failed.length && action==='remove') {
    modal.close()
    toast('已删除 '+success+' 项')
    return
  }
  const open = ['export','remoteExport'].includes(action) && success>0
  const note = open ? '<p>已保存到 '+escapeText(data.folder)+'</p>' : ''
  dialog(verb+'完成 · '+success+' 项成功'+(skipped?'，'+skipped+' 项跳过':'')+(failed.length?'，'+failed.length+' 项失败':''),
    note+'<div class="files">'+result.map(row => '<div class="file"><strong>'+escapeText(row.name || row.ref)+'</strong>'+
    (row.error?'<div class="error">'+escapeText(row.error)+'</div>':row.skipped?'已跳过同名标签':'已'+verb)+
    (row.loaded || []).map(ref=>'<div>'+escapeText(ref)+'</div>').join('')+'</div>').join('')+'</div>',
    open?'打开目录':'完成',open?async () => { await call('openFolder'); modal.close() } : null)
  $('cancel').textContent = '完成'
}
let defaultPlatforms = []
async function start() {
  try {
    if(navigator.platform.includes('Mac')) document.querySelector('kbd').textContent = '⌘ K'
    const saved = await call('settings')
    prefs = saved.prefs
    defaultPlatforms = saved.platforms
    home = saved.home
    version = saved.version
    if(prefs.autoCheckUpdates!==false) checkUpdates(true)
    populateProfiles(await call("registries"),saved.source)
    await changeSource()
  } catch(e) { empty('error','启动失败',e.message,'重试',start) }
}
