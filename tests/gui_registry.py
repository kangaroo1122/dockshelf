"""WebKit test steps using two real, local-only temporary registries."""
from .registry_live import registry, sample, certificate
from dockshelf.service import Service
from dockshelf.engine import Docker
from dockshelf.transfer import archive_images


def scenario(stack, work, chooser):
    tls = certificate(work)
    one = stack.enter_context(registry(work, "研发仓库", tls))
    chooser.get_filename.return_value = str(tls[0])
    two = stack.enter_context(registry(work, "交付仓库"))
    previous = Service()
    saved, = previous.handle("saveRegistry", two)
    opened = previous.request("remoteList", {"id":saved["id"]}, lambda _: None, None)
    assert "value" in opened, opened
    files = [sample(work/"quality.tar"),sample(work/"older.tar","demo/quality-job:old","amd64","06")]
    chooser.get_filenames.return_value = [str(p) for p in files]
    Docker.server_platform = lambda d: "linux/arm64"
    Docker.load = lambda d,path: [archive_images(path)[0]["ref"]]
    Docker.save = lambda d,item,path: sample(path,item.ref)
    return [
        ("typeof ready!=='undefined' && ready && !busy && activeProfile()?.name==='交付仓库' "
         "&& $('source').selectedOptions[0].textContent==='交付仓库' "
         "&& $('manage').nextElementSibling===$('scopeBadge') && !$('scopeBadge').hidden "
         "&& $('scopeBadge').getBoundingClientRect().right < $('connection').getBoundingClientRect().left "
         "&& !$('pull').hidden && $('prune').hidden",
         "$('manage').click()", "restored-registry"),
        ("modal.open && document.querySelector('.profile .pill.unsafe')?.innerText==='HTTP 未加密'",
         "document.querySelector('[data-edit]').click()", "profiles"),
        ("!!$('httpHint') && !$('httpHint').hidden && $('tls-row').hidden",
         "$('reg-user').value='demo'; $('reg-user').oninput(); $('reg-password').value='test-token'; $('testRegistry').click()", None),
        ("!locked && !$('httpWarning').hidden && $('error').innerText.includes('登录风险')",
         "$('acceptHttpRisk').click(); $('testRegistry').click()", "http-risk"),
        ("!locked && $('testResult').innerText.includes('连接成功')", "$('confirm').click()", "http-confirm"),
        ("!busy && ready && activeProfile()?.user==='demo' && $('scopeBadge').innerText.includes('HTTP 未加密')",
         "$('manage').click(); document.querySelector('[data-edit]').click()", None),
        ("!!$('acceptHttpRisk') && $('acceptHttpRisk').checked",
         "$('reg-password').value='test-token'; $('reg-url').value='http://other.example:5000'; $('reg-url').oninput()", None),
        ("!$('acceptHttpRisk').checked && !$('reg-password').value", "$('cancel').click()", None),
        ("modal.open && !!document.querySelector('[data-edit]')", "$('confirm').click()", None),
        ("!!$('reg-name') && !locked", "$('reg-name').value='研发仓库'; $('reg-url').value='"+one["url"]+"'; $('reg-project').value='demo'; $('writable').click(); $('testRegistry').click()",None),
        ("!locked && $('error').innerText.includes('证书验证失败') && $('reg-tls').value==='system'", "$('reg-tls').value='insecure'; $('reg-tls').onchange(); $('testRegistry').click()", "registry-rejected"),
        ("!locked && $('error').innerText.includes('确认风险') && !$('riskWarning').hidden", "$('acceptRisk').click(); $('testRegistry').click()", "registry-risk"),
        ("!locked && $('testResult').innerText.includes('连接成功') && $('reg-tls').value==='insecure'", "$('reg-tls').value='custom'; $('reg-tls').onchange(); $('pickCA').click()", "registry-skip"),
        ("!locked && $('caInfo').textContent.includes('registry.crt')", "$('testRegistry').click()", None),
        ("!locked && $('testResult').innerText.includes('连接成功') && $('reg-tls').value==='custom'","$('confirm').click()","registry-editor"),
        ("!busy && ready && activeProfile()?.tls==='custom' && $('scopeBadge').innerText.includes('指定 CA')","$('manage').click()",None),
        ("modal.open && !!document.querySelector('[data-edit]')","document.querySelectorAll('[data-edit]')[1].click()","tls-profiles"),
        ("!!$('reg-tls') && $('reg-tls').value==='custom' && $('caInfo').innerText.includes('registry.crt')","$('confirm').click()","tls-edit"),
        ("!busy && ready && isRemote() && !$('import').disabled && $('prune').hidden && $('remove').hidden && !list.length","$('import').click()","empty-registry"),
        ("!!$('repo0') && $('repo0').value==='demo/quality-job' && $('tag1').value==='old'","$('confirm').click()","registry-import"),
        ("!locked && $('dialog-title').textContent.includes('确认导入')","$('confirm').click()","registry-confirm"),
        ("!locked && list.length===2 && $('dialog-title').textContent.includes('2 项成功')","$('confirm').click()","registry-result"),
        ("filtered.length===2 && $('rangeInfo').textContent.includes('最新 3 个标签') && $('oldCount').textContent==='1' && document.querySelectorAll('.remote-state').length===2","document.querySelector('.remote-state .link').click()","registry"),
        ("$('dialog-title').textContent==='远程镜像详情' && $('content').innerText.includes('sha256:')","$('confirm').click(); $('range').click()","registry-details"),
        ("!!$('rangeQuery')","$('rangeQuery').value=':stable'; $('confirm').click()",None),
        ("!busy && ready && list.length===1 && !$('rangeInfo').textContent.includes('最新 3 个标签')","$('clearRange').click()",None),
        ("list.length===2 && !busy && $('rangeInfo').textContent.includes('最新 3 个标签')","$('import').click()",None),
        ("!!$('repo0') && !locked","$('confirm').click()",None),
        ("!!$('overwrite0') && !$('overwrite0').checked","$('cancel').click()","registry-conflict"),
        ("!!$('repo0')","$('cancel').click(); $('all').click(); $('copyRemote').click()",None),
        ("!locked && !!$('destination') && $('destination').selectedOptions[0].textContent==='交付仓库' && $('targetInfo').textContent.includes('HTTP 未加密')","$('confirm').click()","registry-copy"),
        ("!locked && $('dialog-title').textContent.includes('确认复制')","$('confirm').click()",None),
        ("!locked && $('dialog-title').textContent.includes('2 项成功')","$('confirm').click(); $('all').click(); $('export').click()",None),
        ("!!$('platform1') && !$('confirm').disabled","$('folder').value="+repr(str(work/"exports"))+"; $('folder').oninput()",None),
        ("!!$('platform1') && !$('confirm').disabled","$('confirm').click()","registry-export"),
        ("!locked && $('dialog-title').textContent.includes('2 项成功')","$('cancel').click(); $('pull').click()",None),
        ("!!$('platform1') && !locked","$('confirm').click()","registry-pull"),
        ("!locked && $('dialog-title').textContent.includes('确认拉取')","$('confirm').click()",None),
        ("!locked && $('dialog-title').textContent.includes('2 项成功')","$('confirm').click(); $('source').value=''; changeSource()",None),
        ("!isRemote() && !busy && ready && $('scopeBadge').hidden && !$('prune').hidden && $('pull').hidden","$('images').querySelector('input').click(); $('push').click()",None),
        ("!!$('destination') && !locked","$('confirm').click()","registry-push"),
        ("!locked && $('dialog-title').textContent.includes('确认推送')","$('confirm').click()",None),
        ("!locked && $('dialog-title').textContent.includes('1 项成功')","$('confirm').click()",None),
    ]
