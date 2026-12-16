'use strict'
let profiles = [], rangeQuery = '', issues = []
const activeProfile = () => profiles.find(p => p.id === $('source').value)
const isRemote = () => !!$('source').value
const selectedItems = () => filtered.filter(item=>chosen.has(item.key))
const verbs = {pull:'拉取',push:'推送',copy:'复制',import:'导入'}

const isHttp = url => /^http:\/\//i.test(url?.trim())
const unsafeConnection = cfg => isHttp(cfg?.url) || cfg?.tls==='insecure'

function connectionLabel(cfg) {
  if(isHttp(cfg?.url)) return 'HTTP 未加密'
  return cfg?.tls==='insecure' ? '未验证证书' : cfg?.tls==='custom' ? '指定 CA' : ''
}
function populateProfiles(entries, selected) {
  profiles = entries
  $('source').replaceChildren(new Option('本地 Docker',''))
  for(const profile of profiles) $('source').add(new Option(profile.name,profile.id))
  $('source').value = selected
}
function changeSource() {
  const remote = isRemote(), cfg = activeProfile()
  $('source').title = remote ? cfg.url : '本地 Docker'
  $('scopeTitle').textContent = remote ? cfg.name : '本地镜像'
  $('scopeBadge').hidden = !remote
  $('scopeBadge').textContent = ['远程',cfg?.writable?'可写':'只读',connectionLabel(cfg)].filter(Boolean).join(' · ')
  $('scopeBadge').classList.toggle('unsafe',unsafeConnection(cfg))
  $('thirdMetric').textContent = remote ? '已同步标签' : '悬空镜像'
  $('sizeLabel').textContent = remote ? '镜像层大小' : '镜像总大小'
  $('sizeLabel').closest('div').title = remote ? '按摘要去重后，各平台镜像层的大小之和，共享层可能重复计入' : '按镜像 ID 去重，共享层可能重复计入'
  $('idHead').textContent = remote ? '本地状态' : '镜像 ID'
  $('import').title = remote ? (cfg.writable ? '直接上传 Docker TAR' : '只读连接，请在仓库管理中开启写入') : '从本地归档导入镜像 (Ctrl+O)'
  $('filter').replaceChildren(new Option('全部镜像','all'),new Option('旧版标签','older'))
  if(remote) {
    for(const label of ['已同步','未拉取','部分平台','架构不同','内容不同','待核对','无法对比']) {
      $('filter').add(new Option(label,'status-'+label))
    }
  } else {
    $('filter').add(new Option('已标记','tagged'))
    $('filter').add(new Option('悬空镜像','dangling'))
  }
  for(const id of ['prune','remove','push']) $(id).hidden = remote
  for(const id of ['pull','copyRemote','remoteScope']) $(id).hidden = !remote
  document.body.classList.toggle('remote',remote)
  selectedGroup = rangeQuery = $('search').value = ''
  $('groupMode').value = 'smart'
  pageIndex = 0
  showRange({errors:[],repositories:0})
  return refresh()
}
$('source').onchange = changeSource

function showRange(data) {
  issues = data.errors
  $('issues').hidden = !issues.length
  $('moreRemote').hidden = !data.more
  $('clearRange').hidden = !rangeQuery
  $('range').textContent = rangeQuery ? '查找 · '+rangeQuery : '查找远程标签'
  const scope = data.tagLimit ? '每个镜像显示最新 '+data.tagLimit+' 个标签' : ''
  const status = data.more ? (rangeQuery ? '还有标签未检查' : '还有镜像未加载') : '已检查 '+data.repositories+' 个镜像路径'
  $('rangeInfo').textContent = data.context ? [scope,status,data.host].filter(Boolean).join(' · ') : ''
  $('rangeInfo').title = data.tagLimit ? '按推送时间选取，仓库未提供时按镜像创建时间选取。可查找更早的标签。' : ''
  $('moreRemote').textContent = rangeQuery ? '加载更多' : '加载更多镜像'
}
$('moreRemote').onclick = () => refresh(true)
$('issues').onclick = () => dialog('部分镜像未能读取', '<div class="files">'+issues.map(x=>'<div class="file">'+escapeText(x)+'</div>').join('')+'</div>','关闭')
function searchRegistry(value) {
  rangeQuery = value.trim()
  selectedGroup = $('search').value = ''
  $('filter').value='all'
  pageIndex = 0
  return refresh()
}
$('clearRange').onclick = () => searchRegistry('')
$('range').onclick = () => {
  dialog('查找远程标签','<div class="path"><input id="rangeQuery" placeholder="输入路径或标签，例如 team/app:2.0" value="'+escapeText(rangeQuery)+'"></div>'+
    '<p class="hint">可查找历史标签。输入镜像路径可查看该镜像的全部标签，留空恢复默认列表。</p>','查找',() => {
    const query = $('rangeQuery').value
    modal.close()
    return searchRegistry(query)
  })
  $('rangeQuery').focus()
  $('rangeQuery').onkeydown = event => { if(event.key==='Enter' && !event.isComposing) $('confirm').click() }
}
function remoteDetails(item) {
  dialog('远程镜像详情','<div class="file"><strong>'+escapeText(item.ref)+'</strong>'+escapeText(item.id)+'</div>'+
    '<p class="hint">创建时间 '+escapeText(item.created)+(item.pushed ? ' · 推送时间 '+escapeText(item.pushed):'')+'</p>'+
    '<div class="files">'+item.platforms.map(name=>'<div class="file">'+escapeText(name)+'</div>').join('')+'</div>','关闭')
}
function remoteStatus(item) {
  const synced = item.status==='已同步'
  const differs = ['内容不同','架构不同','部分平台'].includes(item.status)
  return '<div class="hash remote-state" title="'+escapeText(item.id)+'"><button data-action="details" title="查看平台与摘要" class="link '+(synced?'synced':differs?'differs':'')+'">'+escapeText(item.status)+
    '</button>'+littleButton('copy','copy','复制远程清单摘要')+'</div>'
}
function platformSelect(item, i) {
  const select = document.createElement('select')
  select.className = 'choose-platform'
  select.id = 'platform'+i
  select.setAttribute('aria-label','选择 '+nameOf(item)+' 的平台')
  const configured = prefs.platform && item.platforms.find(p=>p===prefs.platform || p.startsWith(prefs.platform+'/'))
  const preferred = $('groupMode').value==='platform' && selectedGroup ? selectedGroup : configured || item.preferred
  for(const name of item.platforms) select.add(new Option(name,name,name===preferred,name===preferred))
  return select.outerHTML
}

function manage() {
  const html = profiles.length ? profiles.map((cfg,i)=>
    '<div class="profile"><div><strong>'+escapeText(cfg.name)+'</strong><span class="pill">'+(cfg.writable?'可写':'只读')+
    '</span>'+(connectionLabel(cfg)?'<span class="pill '+(unsafeConnection(cfg)?'unsafe':'')+'">'+connectionLabel(cfg)+'</span>':'')+
    '<p class="hint">'+escapeText(cfg.url+(cfg.project?'/'+cfg.project:''))+'</p></div>'+
    '<button class="link" data-edit="'+i+'">编辑</button><button data-open="'+i+'">打开</button></div>').join('') :
    '<div class="intro">'+icon('cloud')+'<h3>连接你的第一个镜像仓库</h3><p class="hint">支持 Harbor、Docker Hub 和 Registry V2。<br>可直接导入或导出 TAR，无需启动本地 Docker。</p></div>'
  dialog('仓库管理',html,'添加仓库',()=>editProfile())
  for(const btn of document.querySelectorAll('[data-edit]')) btn.onclick=()=>editProfile(profiles[btn.dataset.edit])
  for(const btn of document.querySelectorAll('[data-open]')) btn.onclick=()=>{
    $('source').value=profiles[btn.dataset.open].id
    modal.close()
    changeSource()
  }
}
$('manage').onclick = manage
modal.addEventListener('close',()=>{ if($('reg-password')) $('reg-password').value='' })

function editProfile(cfg={}) {
  let cert=cfg.caName ? cfg : null
  const field = (key,title,placeholder,password=false) => '<label>'+title+
    '<input id="reg-'+key+'" type="'+(password?'password':'text')+'" autocomplete="'+(password?'new-password':'off')+
    '" spellcheck="false" placeholder="'+escapeText(placeholder)+'" value="'+escapeText(cfg[key]||'')+'"></label>'
  const form = '<div class="profile-grid">'+field('name','连接名称','例如 公司仓库')+
    '<label>仓库类型<select id="reg-kind"><option value="registry">Registry V2</option><option value="harbor">Harbor</option><option value="hub">Docker Hub</option></select></label>'+
    field('url','仓库地址','https://registry.example.com')+field('project','项目 / 命名空间','可选，Harbor 必填')+'</div>'+
    '<div class="profile-grid solo">'+field('paths','指定镜像路径','可选，多个用逗号分隔，例如 team/app, team/api')+'</div>'+
    '<p class="hint" id="reg-note"></p><div class="profile-grid">'+field('user','用户名','留空匿名访问')+
    field('password','密码 / 访问令牌',cfg.user?'留空沿用原凭据':'访问令牌或密码',true)+'</div>'+
    '<div class="certificate-options"><div class="tls-row" id="tls-row">'+
    '<label for="reg-tls">证书验证</label><select id="reg-tls">'+
    '<option value="system">系统默认（推荐）</option><option value="custom">指定 CA 证书</option>'+
    '<option value="insecure">跳过证书验证</option></select>'+
    '<button id="pickCA" hidden>选择证书</button></div>'+
    '<div id="caInfo" class="hint" hidden></div>'+
    '<label id="riskWarning" class="notice" hidden><input type="checkbox" id="acceptRisk">'+
    '<span>我了解跳过验证后无法确认服务器身份，密码、令牌和镜像可能被截获或篡改。仅用于临时测试。</span></label>'+
    '<p class="notice" id="httpHint" hidden>HTTP 未加密，镜像内容可能被截获或篡改。</p>'+
    '<label id="httpWarning" class="notice" hidden><input type="checkbox" id="acceptHttpRisk">'+
    '<span>HTTP 未加密，账号、密码或令牌可能被截获，镜像可能被篡改。我了解风险，允许通过 HTTP 登录此仓库。</span></label></div>'+
    '<div class="checks"><label><input id="remember" type="checkbox">使用系统凭据存储记住密码</label>'+
    '<label><input id="writable" type="checkbox">允许写入</label></div>'+
    '<div class="checks"><button id="testRegistry" class="link">测试连接</button><span class="hint" id="testResult"></span>'+
    (cfg.id?'<button id="forget" class="link danger">移除连接</button>':'')+'</div>'
  function read() {
    const data = {id:cfg.id,writable:$('writable').checked,remember:$('remember').checked}
    for(const key of ['name','url','project','kind','paths','user','password']) data[key]=$('reg-'+key).value
    data.tls = isHttp(data.url) ? 'system' : $('reg-tls').value
    if(isHttp(data.url) && data.user.trim()) data.acceptHttpRisk=$('acceptHttpRisk').checked
    if(data.tls==='custom') data.caToken=cert?.caToken
    if(data.tls==='insecure') data.acceptRisk=$('acceptRisk').checked
    return data
  }
  dialog(cfg.id?'编辑仓库':'添加仓库',form,'保存并打开',async()=>{
    const draft = read()
    const entries = await call('saveRegistry',draft)
    $('reg-password').value = ''
    populateProfiles(entries,draft.id || entries.find(v=>v.name===draft.name.trim()).id)
    modal.close()
    await changeSource()
  })
  $('cancel').onclick = manage
  $('cancel').textContent = '返回'
  $('reg-tls').value=cfg.tls || 'system'
  function showTLS() {
    const http = isHttp($('reg-url').value)
    const login = !!$('reg-user').value.trim()
    const custom = !http && $('reg-tls').value==='custom'
    $('tls-row').hidden = http
    $('httpHint').hidden = !http || login
    $('httpWarning').hidden = !http || !login
    $('pickCA').hidden = $('caInfo').hidden = !custom
    $('riskWarning').hidden = http || $('reg-tls').value!=='insecure'
    $('pickCA').textContent = cert ? '更换证书' : '选择证书'
    const info = $('caInfo')
    info.textContent = '请选择公开证书（.crt、.pem、.cer 或 .der）。保存后仅此仓库信任所选证书。'
    if(cert) {
      const count = cert.caCount>1 ? ' · 共 '+cert.caCount+' 张证书，首张' : ''
      info.textContent=cert.caName+count+' · SHA-256 '+cert.caFingerprint
    }
  }
  function clearCheck() {
    if(!locked) { $('testResult').textContent=''; showError() }
  }
  for(const field of $('content').querySelectorAll('input,select')) field.addEventListener('input',clearCheck)
  $('reg-tls').onchange = () => {
    $('acceptRisk').checked=false
    showTLS()
  }
  $('reg-url').oninput = $('reg-user').oninput = () => {
    $('acceptHttpRisk').checked=false
    $('acceptRisk').checked=false
    $('reg-password').value=''
    $('reg-password').placeholder='访问令牌或密码'
    showTLS()
  }
  $('pickCA').onclick=async()=>{
    if(locked) return
    clearCheck()
    lock(true)
    try {
      const picked=await call('chooseCertificate')
      if(picked) {
        cert=picked
        showTLS()
      }
    } catch(e) { showError(e.message) }
    finally { lock(false) }
  }
  $('reg-kind').value = cfg.kind || 'registry'
  $('reg-kind').onchange = () => {
    const hub = $('reg-kind').value==='hub'
    const previous = $('reg-url').value
    $('reg-url').disabled = hub
    if(hub) $('reg-url').value = 'https://registry-1.docker.io'
    else if($('reg-url').value==='https://registry-1.docker.io') $('reg-url').value = ''
    if(previous!==$('reg-url').value) $('reg-url').oninput()
    $('acceptRisk').checked=false
    showTLS()
    $('reg-note').textContent = hub ? 'Docker Hub 请填写镜像路径，例如 library/nginx。' : '不填路径时自动列出目录。若仓库限制目录权限，请指定完整镜像路径。'
  }
  $('reg-kind').onchange()
  $('acceptHttpRisk').checked=!!cfg.httpAuthFor
  $('remember').checked=!!cfg.remember
  $('writable').checked=!!cfg.writable
  $('testRegistry').onclick=async()=>{
    if(locked) return
    lock(true)
    showError()
    $('testResult').textContent='正在连接…'
    $('testRegistry').scrollIntoView({block:'nearest'})
    try {
      const count = await call('testRegistry',read())
      $('testResult').textContent='连接成功 · '+count+' 个镜像路径'
    } catch(e) { $('testResult').textContent=''; showError(e.message) }
    finally { lock(false) }
  }
  if(cfg.id) $('forget').onclick=()=>{
    if(locked) return
    dialog('移除连接','<p>将从本机移除「'+escapeText(cfg.name)+'」的连接配置和已保存的凭据。远程镜像保持不变。</p>','移除连接',async()=>{
      const current=$('source').value
      populateProfiles(await call('forgetRegistry',{id:cfg.id}),current===cfg.id?'':current)
      modal.close()
      if(current===cfg.id) await changeSource()
    },true)
  }
  $('reg-name').focus()
}
$('push').onclick = () => transferDialog('push',selectedItems())
$('copyRemote').onclick = () => transferDialog('copy',selectedItems())
$('pull').onclick = () => transferDialog('pull',selectedItems())

async function transferDialog(kind, items) {
  if(busy) return
  const pull = kind==='pull', upload = kind==='import'
  const destinations = profiles.filter(x=>x.writable && (!upload || x.id===$('source').value))
  if(!pull && !destinations.length) {
    dialog('需要可写仓库','<p>请添加一个目标仓库，或编辑现有连接并勾选「允许写入」。</p>','仓库管理',manage)
    return
  }
  busy=true
  actions()
  try {
    if(upload && !await call('chooseArchives',{folder:prefs.folder})) return
    dialog('准备'+verbs[kind],'<p>正在检查镜像…</p>','请稍候')
    lock(true)
    const entries = await call('transferStart',{kind,keys:items.map(v=>v.key)})
    const destination = destinations.find(x=>x.id!==$('source').value) || destinations[0]
    let target = destination?.id
    let draft
    function edit() {
      const list = entries.map((v,i)=>{
        const part = pull ? platformSelect(items[i],i) :
          '<div class="path names"><input aria-label="目标镜像路径" id="repo'+i+'" placeholder="项目/镜像名称"><input aria-label="目标标签" id="tag'+i+'" placeholder="标签"></div>'
        const title = [v.label,v.ref,v.platform].filter(Boolean).join(' · ')
        return '<div class="file"><label class="source-row"><input type="checkbox" id="pick'+i+'" checked>'+escapeText(title)+'</label>'+part+'</div>'
      }).join('')
      const selector = pull ? '<p>目标为本机 Docker，可为每个标签选择一个平台。</p>' :
        '<div class="destination"><b>目标仓库</b><select id="destination">'+destinations.map(p=>'<option value="'+p.id+'">'+escapeText(p.name)+'</option>').join('')+'</select></div>'+
        '<p class="hint" id="targetInfo"></p>'
      const hint = {import:'直接上传归档，不会载入本机 Docker。',push:'临时导出所选镜像后上传，保留原有本地标签。',
        copy:'保留清单摘要，复制该标签的全部平台。',pull:'需要运行本机 Docker，并预留临时归档空间。'}[kind]
      dialog(verbs[kind]+'镜像 · '+entries.length+' 项',selector+'<div class="files transfers">'+list+
        '</div><p class="hint">'+hint+'</p>','检查目标',async()=>{
        target = $('destination')?.value
        draft = entries.map((_,i)=>({selected:$('pick'+i).checked,repo:$('repo'+i)?.value,tag:$('tag'+i)?.value,platform:$('platform'+i)?.value}))
        const plan = await call('transferCheck',{id:target,targets:draft})
        const details = plan.map((v,i)=>'<div class="file">'+escapeText(v.source)+(v.platform?' · '+escapeText(v.platform):'')+
          '<strong>→ '+escapeText(v.ref)+'</strong>'+(v.exists?'<label class="source-row conflict"><input type="checkbox" id="overwrite'+i+'">已有同名标签，勾选覆盖</label>':'')+'</div>').join('')
        const count = plan.filter(v=>v.exists).length
        const note = count ? '<div class="notice">'+count+' 个目标标签已存在，默认跳过。可返回修改名称或标签。</div>' : ''
        const where = pull?'本机 Docker':profiles.find(p=>p.id===target).name
        dialog('确认'+verbs[kind]+' · '+where,'<div class="files transfers">'+details+'</div>'+note,'确认'+verbs[kind],()=>{
          const overwrite = plan.filter((v,i)=>v.exists && $('overwrite'+i).checked).map(v=>v.ref)
          return run('transferRun',{verb:verbs[kind],overwrite})
        })
        $('cancel').textContent='返回修改'
        $('cancel').onclick=edit
      })
      if(!pull) {
        $('destination').value = target
        $('destination').onchange=()=>{
          const cfg=destinations.find(c=>c.id===$('destination').value)
          $('targetInfo').textContent=[cfg.url,connectionLabel(cfg),'可修改项目、镜像名称与标签'].filter(Boolean).join(' · ')
          $('targetInfo').classList.toggle('warning-text',unsafeConnection(cfg))
          entries.forEach((v,i)=>{
            $('repo'+i).value = cfg.project && v.repo && !v.repo.startsWith(cfg.project+'/') ? cfg.project+'/'+v.repo.split('/').pop() : v.repo
            $('tag'+i).value = v.tag
          })
        }
        $('destination').onchange()
      }
      if(draft) draft.forEach((v,i)=>{
        $('pick'+i).checked=v.selected
        for(const key of pull?['platform']:['repo','tag']) $(key+i).value=v[key]
      })
    }
    edit()
  } catch(e) { dialog('无法准备'+verbs[kind],'<p>'+escapeText(e.message)+'</p>','关闭') }
  finally { busy=false; actions() }
}
if(bridge || window.pywebview?.api) start()
else window.addEventListener('pywebviewready',start,{once:true})
