'use strict'
const updateDialog = $('updateDialog')
let updateInfo, updateAsset, updateState = 'idle', checkingUpdates = false
let cancellingUpdate = false
const updateFormat = name => name.endsWith('.tar.gz') ? 'TAR.GZ' : name.split('.').pop().toUpperCase()

function updateError(message = '') {
  $('updateError').textContent = message
  $('updateError').hidden = !message
}

function updateNotice(message, failed = false) {
  if(updateDialog.open) return updateError(message)
  const notice = $('updateStatus')
  if(!modal.open || !notice) return toast(message, failed)
  notice.textContent = message
  notice.hidden = false
  notice.classList.toggle('failed', failed)
  setTimeout(() => { if(notice.textContent === message) notice.hidden = true }, 4000)
}

async function openRelease() {
  try { await call('openRelease') }
  catch(e) { updateNotice(e.message, true) }
}

function bindUpdateSettings() {
  $('releasePage').onclick = openRelease
  $('checkUpdate').onclick = () => updateInfo?.available ? showUpdate() : checkUpdates()
  renderUpdateEntry()
}

function renderUpdateEntry() {
  const available = updateInfo?.available
  const entry = $('updateEntry')
  const labels = {downloading:'下载中', ready:'立即安装', failed:'下载失败', installFailed:'安装失败'}
  const label = labels[updateState]
  entry.hidden = !label
  if(label) {
    entry.className = 'plain ' + (updateState === 'installFailed' ? 'failed' : updateState)
    entry.innerHTML = icon(updateState === 'ready' ? 'check' : updateState === 'downloading' ? 'pull' : 'error') +
      '<span>' + (updateState === 'downloading' ? $('updatePercent').textContent : label) + '</span>'
    entry.title = '软件更新 · ' + updateInfo.latest
  }
  const settings = $('settings')
  settings.classList.toggle('has-update', available && updateState === 'available')
  settings.title = available ? '软件更新 · '+updateInfo.latest : ''
  settings.setAttribute('aria-label', available ? '设置，'+settings.title : '设置')
  const check = $('checkUpdate')
  if(!check) return
  check.disabled = checkingUpdates
  check.textContent = checkingUpdates ? '检查中…' : label || (available ? '发现新版' : '检查更新')
}

async function checkUpdates(automatic = false) {
  if(checkingUpdates || updateState === 'downloading' || updateState === 'installing') return
  const rechecking = updateDialog.open
  checkingUpdates = true
  if(rechecking) {
    $('updateExtra').textContent = '检查中…'
    $('updateExtra').disabled = $('updatePrimary').disabled = true
  }
  renderUpdateEntry()
  updateError()
  if($('updateStatus')) $('updateStatus').hidden = true
  try {
    updateInfo = await call('checkUpdate', {automatic})
    updateAsset = updateInfo.ready || updateInfo.assets[0]
    updateState = updateInfo.ready ? 'ready' : updateInfo.available ? 'available' : 'idle'
    if(automatic || (rechecking && !updateDialog.open)) return
    if(updateInfo.available) showUpdate()
    else {
      if(updateDialog.open) updateDialog.close()
      updateNotice('已是最新版本')
    }
  } catch(e) {
    if(!automatic) updateNotice(e.message, true)
  } finally {
    checkingUpdates = false
    if(rechecking && updateDialog.open) renderUpdate()
    renderUpdateEntry()
  }
}

function showUpdate() {
  $('toast').hidden = true
  if(!updateDialog.open) updateDialog.showModal()
  renderUpdate()
}
$('updateEntry').onclick = showUpdate

function hideUpdate() {
  if(updateState === 'installing') return
  updateDialog.close()
  // Keep unsaved settings intact when returning from the update window.
  if(modal.open && $('checkUpdate') && !settingsChanged()) modal.close()
}
function settingsChanged() {
  return $('folder').value !== prefs.folder || $('defaultPlatform').value !== (prefs.platform || '') ||
    $('autoCheckUpdates').checked !== (prefs.autoCheckUpdates !== false) ||
    document.querySelector('input[name=mode]:checked').value !== prefs.mode
}
$('closeUpdate').onclick = hideUpdate
updateDialog.oncancel = event => {
  event.preventDefault()
  hideUpdate()
}

function updateButton(id, label, action, disabled = false) {
  const button = $(id)
  button.hidden = !label
  button.textContent = label
  button.onclick = action
  button.disabled = disabled
}

function renderUpdate() {
  const {latest, target, assets, notes, sizes} = updateInfo
  const downloading = updateState === 'downloading'
  const ready = updateState === 'ready'
  const installing = updateState === 'installing'
  const installFailed = updateState === 'installFailed'
  const failed = updateState === 'failed' || installFailed
  const available = updateState === 'available'
  const platform = target?.split('-')
  const system = {windows:'Windows', macos:'macOS', linux:'Linux'}[platform?.[0]]
  const title = $('updateTitle')
  const subtitle = $('updateSubtitle')
  $('updateNotes').hidden = !available || !notes
  $('updateNotes').querySelector('p').textContent = notes.replace(/^[*-] /gm, '• ')
  $('updateTransfer').hidden = !downloading
  $('updatePackage').hidden = !available || !updateAsset
  $('closeUpdate').disabled = installing
  $('closeUpdate').title = downloading ? '转到后台下载' : '关闭'
  $('updateMark').hidden = !ready && !failed
  $('updateMark').innerHTML = icon(failed ? 'error' : 'check')
  updateDialog.className = updateState
  updateButton('updateExtra', '', null)
  updateButton('updateLater', '稍后再说', hideUpdate)
  if(downloading) {
    title.textContent = cancellingUpdate ? '正在取消下载…' : '正在下载 '+latest
    subtitle.textContent = updateAsset
    updateButton('updateLater', '取消下载', cancelUpdate, cancellingUpdate)
    updateButton('updatePrimary', '后台下载', hideUpdate)
  } else if(ready || installing || installFailed) {
    title.textContent = installFailed ? '安装失败' : installing ? '正在启动安装…' : '新版本已准备就绪'
    subtitle.textContent = installFailed ? updateAsset : latest+' · SHA-256 校验通过'
    updateButton('updateExtra', '打开所在目录', async () => {
      try { await call('openUpdateFolder') }
      catch(e) { updateError(e.message) }
    }, installing)
    if(installFailed) {
      updateButton('updatePrimary', '重新检查', () => checkUpdates())
      return
    }
    updateButton('updateLater', '稍后安装', hideUpdate, installing)
    updateButton('updatePrimary', installing ? '安装中…' : '立即安装', installUpdate, installing)
  } else {
    title.textContent = failed ? '下载失败' : '发现新版本 '+latest
    subtitle.textContent = failed ? updateAsset : '当前版本 v'+version
    updateButton('updateExtra', '重新检查', () => checkUpdates())
    if(!updateAsset) {
      subtitle.textContent = '暂时没有适用于当前系统且可校验的安装包。'
      updateButton('updatePrimary', 'GitHub 发布页', openRelease)
      return
    }
    const format = $('updateFormat')
    format.hidden = assets.length < 2
    format.replaceChildren(...assets.map(name => new Option(updateFormat(name), name)))
    format.value = updateAsset
    format.onchange = () => {
      updateAsset = format.value
      renderUpdate()
    }
    const ext = format.hidden ? ' · '+updateFormat(updateAsset) : ''
    $('updatePackage').querySelector('span').textContent =
      system+' '+platform[1].toUpperCase()+ext+' · '+size(sizes[updateAsset])
    updateButton('updatePrimary', failed ? '重新下载' : '立即下载', downloadUpdate)
  }
}

function updateProgress({received, total, speed}) {
  if(updateState !== 'downloading') return
  const percent = Math.floor(received / total * 100)+'%'
  const seconds = speed && Math.ceil((total-received) / speed)
  $('updateProgress').max = total
  $('updateProgress').value = received
  $('updatePercent').textContent = percent
  $('updateEntry').querySelector('span').textContent = percent
  $('updateBytes').textContent = size(received)+' / '+size(total)
  $('updateSpeed').textContent = received === total ? '正在校验安装包…' : speed ? size(speed)+'/s' : '正在连接…'
  $('updateEta').textContent = seconds ? '预计剩余 '+(seconds < 60 ? seconds+' 秒' : Math.ceil(seconds/60)+' 分钟') : ''
}

async function downloadUpdate() {
  if(checkingUpdates || updateState === 'downloading') return
  updateError()
  cancellingUpdate = false
  updateState = 'downloading'
  renderUpdateEntry()
  renderUpdate()
  updateProgress({received:0, total:updateInfo.sizes[updateAsset], speed:0})
  try {
    const done = await call('downloadUpdate', {asset:updateAsset})
    updateState = done ? 'ready' : 'available'
    updateError()
    if(done && !updateDialog.open) updateNotice('新版本已下载并通过校验，可在右上角安装')
  } catch(e) {
    updateState = 'failed'
    updateError(e.message)
    if(!updateDialog.open) updateNotice('更新下载失败，点击右上角重试', true)
  }
  renderUpdateEntry()
  renderUpdate()
}

async function cancelUpdate() {
  cancellingUpdate = true
  renderUpdate()
  try { await call('cancelUpdate') }
  catch(e) {
    cancellingUpdate = false
    updateError(e.message)
    renderUpdate()
  }
}

async function installUpdate() {
  if(busy || locked) return updateError('请等待镜像操作完成后再安装。')
  updateState = 'installing'
  updateError()
  renderUpdate()
  try {
    const result = await call('installUpdate')
    if(result === 'exit') return
    updateState = 'ready'
    if(result === 'installed') {
      updateState = 'idle'
      updateInfo = null
    }
    hideUpdate()
    updateNotice(result === 'installed' ? '安装完成，重新打开镜仓即可使用新版本' : '已打开安装包，请按系统提示完成安装')
  } catch(e) {
    updateState = 'installFailed'
    updateError(e.message)
    renderUpdate()
  }
  renderUpdateEntry()
}
