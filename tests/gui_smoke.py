"""Run with python3 -m tests.gui_smoke from a Linux desktop session."""
import hashlib
import io
import os
import sys
import tempfile
import time
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import GLib, Gtk, Gdk, WebKit2

from dockshelf import desktop, service, updates
from dockshelf.engine import Docker, Image, created_at
from tests.test_import import make_archive
from unittest.mock import Mock

work = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = work.name
out = Path(sys.argv[1] if len(sys.argv) > 1 else work.name)
out.mkdir(exist_ok=True)
fixture = "--fixture" in sys.argv
installers = updates.products(updates.current_target())
payload = bytes(9200000)
metadata = {"digest": "sha256:"+hashlib.sha256(payload).hexdigest(), "size": len(payload)}
updates.fetch_release = Mock(return_value={
    "tag": "v99.0.0", "assets": dict.fromkeys(installers, metadata),
    "notes": "- 可以在镜仓内下载更新，下载期间可继续管理镜像。\n- 标题栏显示下载进度，下载失败后可以重试。"
})


class SlowDownload(io.BytesIO):
    def read1(self, size):
        time.sleep(.04)
        return super().read1(size)


updates.urlopen = Mock(side_effect=[SlowDownload(payload), io.BytesIO(b"broken"), SlowDownload(payload)])
updates.launch_installer = Mock(side_effect=[OSError("unavailable"), "opened"])
service.show_folder = Mock(return_value=None)
updates.webbrowser.open_new_tab = Mock(return_value=True)
if "--compact" in sys.argv:
    desktop.SIZE = desktop.MIN_SIZE
if fixture:
    rows = [('demo-team/report-worker', '1.2.0'), ('demo-team/report-worker','1.1.0'),
            ('redis','stable'), ('redis','dev'), ('',''), ('python','3.11-slim'), ('postgres','16'), ('localhost:5000/team/app','latest')]
    images = {}
    for index, (repo, tag) in enumerate(rows):
        identifier = 'sha256:' + str(index) * 64
        image = Image(identifier, repo, tag, f'{repo}:{tag}' if repo else identifier, 124000000,
                      created_at(f"2026-04-{15-index:02} 10:27:05 +0800 CST"), not tag)
        images[image.key] = image
    Docker.current = staticmethod(lambda: Docker('unix:///test', 'demo'))
    Docker.images = lambda self: images
    platforms = [
        ["linux/arm64"], ["linux/amd64"], ["linux/amd64", "linux/arm64"],
        ["linux/arm/v7"], [], ["linux/amd64"], ["linux/amd64"], ["windows/amd64"]
    ]
    platform_map = {item.id: names for item,names in zip(images.values(),platforms)}
    Docker.platforms = lambda self, items: platform_map
    Docker.save = lambda self, item, path: path.write_bytes(b'archive')
    Docker.remove = lambda self, item: images.pop(item.key)
    def prune(_self):
        for item in list(images.values()):
            if item.dangling:
                images.pop(item.key)
        return '124MB'
    Docker.prune = prune
    imports = Path(work.name)/"imports"
    imports.mkdir()
    source = make_archive(imports/"导入 示例.tar", "example/restored:1", "redis:stable")
    second = make_archive(imports/"服务.tar", "example/restored-worker:2")
    chooser = Mock()
    chooser.run.return_value = Gtk.ResponseType.ACCEPT
    chooser.get_filenames.return_value = [str(source),str(second)]
    Gtk.FileChooserNative.new = Mock(return_value=chooser)
    def load(_self, path):
        assert path in (source,second)
        repo,tag,letter = ("example/restored","1","a") if path == source else ("example/restored-worker","2","b")
        item = Image("sha256:"+letter*64, repo, tag, f"{repo}:{tag}", 1234000, 1790000000, False)
        images[item.key] = item
        return [item.ref,"redis:stable"] if path == source else [item.ref]
    Docker.load = load

steps = [
    ("typeof ready !== 'undefined' && ready && !busy && list.length > 0", "document.title", None),
    ("ready", "document.title", "home"),
    ("$('settings').classList.contains('has-update')", "$('settings').click()", None),
    ("$('autoCheckUpdates')?.checked && $('checkUpdate').textContent==='发现新版'", "$('checkUpdate').click()", "update-settings"),
    ("updateDialog.open && $('updateNotes').textContent.includes('标题栏')", "$('updateExtra').click()", "update"),
    ("!checkingUpdates && !$('updateFormat').hidden", "$('updatePrimary').click()", None),
    ("$('updateProgress').value>0 && $('updateSpeed').textContent.includes('/s')", "$('updateLater').click()", "downloading"),
    ("updateState==='available' && !$('updatePrimary').disabled", "$('updatePrimary').click()", None),
    ("updateState==='failed' && $('updateError').textContent.includes('SHA-256')", "$('updatePrimary').click()", "download-error"),
    ("updateState==='downloading' && $('updateProgress').value>0", "$('closeUpdate').click()", None),
    ("!modal.open && !updateDialog.open && $('updateEntry').textContent.includes('%')", "$('refresh').click()", "background"),
    ("!busy && ready", "$('updateEntry').click()", None),
    ("updateDialog.open && updateState==='downloading'", "$('updatePrimary').click()", "resumed"),
    ("!updateDialog.open && $('updateEntry').textContent.includes('立即安装')", "$('updateEntry').click()", "downloaded"),
    ("updateDialog.open && $('updateSubtitle').textContent.includes('校验通过')", "$('updateExtra').click()", "ready"),
    ("updateState==='ready'", "$('updatePrimary').click()", None),
    ("updateState==='installFailed' && !$('updateError').hidden", "$('updatePrimary').click()", "install-error"),
    ("updateState==='ready' && !checkingUpdates", "$('updatePrimary').click()", None),
    ("!updateDialog.open", "$('settings').click()", None),
    ("$('autoCheckUpdates')?.checked", "$('autoCheckUpdates').click(); $('checkUpdate').click()", None),
    ("updateDialog.open", "$('updateLater').click()", None),
    ("modal.open && !updateDialog.open && !$('autoCheckUpdates').checked", "true", None),
    ("$('folder') !== null && document.querySelector('input[value=overwrite]').checked", "document.querySelector('input[value=number]').click(); $('defaultPlatform').value='linux/amd64'; $('folder').value="+repr(work.name)+"; $('confirm').click()", "settings"),
    ("!modal.open && prefs.mode === 'number' && prefs.autoCheckUpdates===false", "$('settings').click()", None),
    ("!$('autoCheckUpdates').checked && document.querySelector('input[value=number]')?.checked && $('defaultPlatform').value==='linux/amd64' && $('folder').value==="+repr(work.name), "$('close').click()", "number"),
    ("true", "$('search').value = 'not-a-matching-id'; $('search').oninput()", None),
    ("!filtered.length", "$('clear').click(); $('images').querySelector('input').click()", None),
    ("chosen.size === 1", "$('export').click()", "selected"),
    ("!!$('preview') && !$('confirm').disabled", "$('cancel').click()", "preview"),
]
if fixture:
    # The sample includes wrapped repository names and a multi-platform image.
    visible_rows = 4 if "--compact" in sys.argv else 6
    steps.insert(2, (
        f"$('images').rows[{visible_rows - 1}].getBoundingClientRect().bottom <= "
        "document.querySelector('.viewport').getBoundingClientRect().bottom + 0.5 && "
        "$('total').previousElementSibling.getBoundingClientRect().bottom <= $('total').getBoundingClientRect().top && "
        "$('oldToggle').getBoundingClientRect().right < document.querySelector('.summary .art').getBoundingClientRect().left",
        "document.title", None))
    (Path(work.name)/'report-worker.tar').write_bytes(b'keep-me')
    steps.extend([
        ("document.querySelector('.platforms').textContent==='linux/arm64' && document.querySelectorAll('.platforms')[2].children.length===2 && document.querySelectorAll('.platforms')[4].textContent==='未知'", "document.querySelector('[data-sort=platform]').click()", None),
        ("sortKey==='platform' && ascending", "$('search').value='REDIS ARM64'; $('search').oninput()", "platform-sort"),
        ("filtered.length===1 && filtered[0].ref==='redis:stable' && !chosen.size", "$('clear').click(); $('groupMode').value='platform'; $('groupMode').onchange()", None),
        ("groupCounts.length===6 && groupCounts[0][1]===8 && groupCounts.some(([n,c])=>n==='linux/amd64' && c===4)", "$('groupList').querySelector('[data-name=\"linux/arm64\"]').click()", "platform-groups"),
        ("filtered.length===2 && filtered.every(item => item.platforms.includes('linux/arm64'))", "$('all').click()", "platform-filter"),
        ("chosen.size===2", "$('groupMode').value='smart'; $('groupMode').onchange(); document.querySelector('[data-sort=timestamp]').click()", None),
        ("!$('groups').hidden && groupCounts.length===7", "$('browseGroups').click()", "groups"),
        ("$('groupPicker').open", "$('groupQuery').value='DEMO'; $('groupQuery').oninput()", "groups-all"),
        ("$('groupOptions').children.length===1", "$('groupOptions').firstChild.click()", "group-search"),
        ("!$('groupPicker').open && selectedGroup==='demo-team' && filtered.length===2 && !chosen.size", "$('all').click()", "group-selected"),
        ("chosen.size===2 && filtered.every(x => x.repo.startsWith('demo-team/'))", "$('oldToggle').click()", None),
        ("chosen.size===0 && filtered.length===1 && filtered[0].tag==='1.1.0'", "$('all').click()", "group-old"),
        ("chosen.size===1", "$('groupMode').value='registry'; $('groupMode').onchange(); $('oldToggle').click()", None),
        ("!chosen.size && !selectedGroup && groupCounts.length===4", "$('groupList').querySelector('[data-name=\"docker.io\"]').click()", "registries"),
        ("selectedGroup==='docker.io' && filtered.length===6", "$('search').value='python'; $('search').oninput()", None),
        ("filtered.length===1 && filtered[0].repo==='python'", "$('clear').click(); $('refresh').click()", None),
        ("ready && !busy && selectedGroup==='docker.io' && filtered.length===6", "$('groupMode').value='repo'; $('groupMode').onchange(); $('browseGroups').click()", None),
        ("$('groupPicker').open && groupCounts.length===7", "$('groupOptions').querySelector('[data-name=redis]').click()", "repositories"),
        ("selectedGroup==='redis' && filtered.length===2", "$('groupMode').value='smart'; $('groupMode').onchange()", None),
        ("$('oldCount').textContent==='2' && document.querySelectorAll('.old-badge').length===2", "$('oldToggle').click()", None),
        ("filtered.length===2 && filtered.every(x=>x.newerTag) && chosen.size===0", "$('all').click()", "older"),
        ("chosen.size===2", "$('search').value='REPORT'; $('search').oninput()", None),
        ("filtered.length===1 && filtered[0].tag==='1.1.0' && chosen.size===0", "$('showAll').click()", "filtered"),
        ("filtered.length===2", "$('search').value='REPORT'; $('search').oninput(); $('all').click(); $('export').click()", None),
        ("!!$('preview') && !$('confirm').disabled && $('preview').innerText.includes('report-worker (2).tar')", "$('folder').value="+repr(work.name)+"; $('folder').oninput()", "batch"),
        ("!!$('preview') && !$('confirm').disabled", "$('confirm').click()", None),
        ("!locked && $('dialog-title').textContent.includes('2 项成功')", "$('cancel').click(); $('clear').click(); $('filter').value='older'; $('filter').onchange(); $('all').click(); $('remove').click()", "export"),
        ("$('dialog-title').textContent.includes('删除') && document.querySelectorAll('.comparison').length===2 && $('content').innerText.includes('1.2.0')", "$('confirm').click()", "delete"),
        ("!locked && !modal.open && list.length===6 && filtered.length===0 && $('oldCount').textContent==='0' && list.some(x=>x.tag==='1.2.0') && list.some(x=>x.tag==='stable')", "$('showAll').click(); $('prune').click()", "no-older"),
        ("$('dialog-title').textContent.includes('清理')", "$('confirm').click()", "prune"),
        ("!locked && !modal.open && list.length===5", "$('clear').click()", None),
        ("true", "$('browseGroups').click()", "remaining"),
        ("$('groupPicker').open", "$('groupOptions').querySelector('[data-name=开发环境]').click(); $('import').click()", None),
        ("!locked && $('confirm').textContent==='确认导入' && $('content').innerText.includes('标签重复')", "$('cancel').click()", "import-preview"),
        ("!modal.open && list.length===5", "$('import').click()", None),
        ("modal.open && !locked && $('confirm').textContent==='确认导入'", "$('confirm').click()", None),
        ("!locked && list.length===7 && $('dialog-title').innerText.includes('导入完成') && $('content').innerText.includes('example/restored-worker:2') && $('content').innerText.includes('example/restored:1')", "$('confirm').click()", "import-result"),
        ("!modal.open && !selectedGroup && filtered.some(item=>item.ref==='example/restored:1') && groupCounts.some(([n,c])=>n==='example' && c===2)", "$('groupMode').value='prefix'; $('groupMode').onchange(); document.dispatchEvent(new KeyboardEvent('keydown',{key:'g',ctrlKey:true}))", "imported"),
        ("$('groupPicker').open && groupCounts.some(([n,c])=>n==='example/restored…' && c===2)", "$('groupQuery').value='restored'; $('groupQuery').oninput(); $('groupQuery').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))", "prefix-options"),
        ("!$('groupPicker').open && filtered.length===2 && filtered.every(x=>x.repo.startsWith('example/restored'))", "$('all').click(); $('search').value='postgres'; $('search').oninput()", "prefix"),
        ("filtered.length===0 && !chosen.size && !$('empty').hidden", "$('empty').querySelector('button').click()", "empty-group"),
        ("filtered.length===7 && !selectedGroup && !chosen.size","true",None),
    ])
else:
    steps = steps[:2]  # The host Docker connection is used for read-only checks only.

from contextlib import ExitStack
stack = ExitStack()
remote = "--registry" in sys.argv
if remote:
    from tests.gui_registry import scenario
    steps = scenario(stack,Path(work.name),chooser)
until = time.monotonic()+40
done = False
def take(win, name):
    width, height = win.get_size()
    shot = Gdk.pixbuf_get_from_window(win.get_window(),0,0,width,height)
    if shot:
        shot.savev(str(out/(name+'.png')), 'png', [], [])

def advance():
    global done
    windows = [win for win in Gtk.Window.list_toplevels() if isinstance(win,Gtk.ApplicationWindow)]
    if not windows:
        return True
    win = windows[0]
    view = win.get_child()
    if not steps:
        done = True
        win.destroy()
        return False
    condition, js, shot = steps[0]
    if time.monotonic()>until:
        print("Timeout:", condition, flush=True)
        take(win,"timeout")
        win.destroy()
        return False

    def check(web, task):
        try:
            if web.evaluate_javascript_finish(task).to_boolean():
                if shot:
                    take(win, shot)
                print("OK",condition,flush=True)
                steps.pop(0)
                web.evaluate_javascript('void (()=>{'+js+'})()',-1,None,None,None)
        except GLib.Error as error:
            print(str(error),flush=True)
        GLib.timeout_add(370,advance)
    view.evaluate_javascript('Boolean('+condition+')',-1,None,None,None,check)
    return False
GLib.timeout_add(1000,advance)
with stack:
    desktop.linux("io.dockshelf.RegistryTest" if remote else "io.dockshelf.GuiTest")
if not done:
    raise SystemExit(1)
if remote:
    assert len(list((Path(work.name)/"exports").glob("*.tar"))) == 2
elif fixture:
    assert updates.fetch_release.call_count == 3
    updates.webbrowser.open_new_tab.assert_not_called()
    assert updates.launch_installer.call_count == 2
    updates.launch_installer.assert_called_with(Path(work.name) / "dockshelf/updates" / installers[0])
    service.show_folder.assert_called_once_with(Path(work.name) / "dockshelf/updates")
    chooser.set_select_multiple.assert_called_with(True)
    assert source.is_file() and second.is_file()
    assert len(list(Path(work.name).glob("*.tar"))) == 3
    assert (Path(work.name)/'report-worker.tar').read_bytes() == b'keep-me'
    assert (Path(work.name)/'report-worker (1).tar').read_bytes() == b'archive'
    assert (Path(work.name)/'report-worker (2).tar').read_bytes() == b'archive'
