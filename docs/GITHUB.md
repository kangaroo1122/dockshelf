# 用 GitHub Actions 构建并发布镜仓

## 首次推送

在 GitHub 创建空仓库，使用 `main` 作为默认分支。在本地项目根目录执行以下命令，将示例地址换成仓库的克隆地址。如果已经设置了 `origin`，只需执行第二条命令。

```bash
git remote add origin https://github.com/OWNER/dockshelf.git
git push -u origin main
```

在仓库的 **Actions → DockShelf installers** 查看构建进度。发布成功后打开 **Releases → DockShelf v1.8.0 → Assets**，直接下载对应的安装文件。页面中的 Source code 是 GitHub 生成的源码归档。

## 构建与版本

- 推送 `main` 会自动构建六个目标。要单独测试或补发，进入 **Actions → DockShelf installers → Run workflow**，在 `main` 选择一个目标，或用 `all` 构建全部。手动选择其他分支时只构建，不写入 Releases。
- [工作流](../.github/workflows/build.yml)使用 [GitHub 托管节点](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)。无需配置自托管机器。私有仓库运行会消耗账号的 Actions 额度。
- [应用版本](../dockshelf/__init__.py)是发布版本的唯一来源。`VERSION = "1.8.0"` 对应 `DockShelf v1.8.0` 和标签 `v1.8.0`。发布下个版本时修改 `VERSION` 并推送即可，无需手动创建标签。
- 同版本的重跑只替换本次成功构建的文件。其他平台保留同版本之前的安装包。首次构建即使部分平台失败，成功的文件也可下载。全部失败时不创建空 Release。不同版本的安装包不会合并。
- 版本标签指向首次发布的提交。同版本重跑不会移动标签，发布说明会列出最近构建的提交和文件。对外发布代码更改时建议递增版本号，便于从标签复现构建。
- 两个 Linux 任务都会生成通用包，发布时只保留一份。两者都成功时使用 AMD64 任务的通用包。每个 Release 都有一份覆盖该版本全部安装文件的 `SHA256SUMS`。

| 目标 | 托管节点 | Release 文件 |
| --- | --- | --- |
| `linux-amd64` | `ubuntu-24.04` | `dockshelf_amd64.deb`、`dockshelf-linux-amd64.tar.gz` |
| `linux-arm64` | `ubuntu-24.04-arm` | `dockshelf_arm64.deb`、`dockshelf-linux-arm64.tar.gz` |
| Linux 通用包 | 任一 Linux 任务 | `dockshelf_all.deb` |
| `windows-amd64` | `windows-2025` | `DockShelf-windows-amd64.exe` |
| `windows-arm64` | `windows-11-arm` | `DockShelf-windows-arm64.exe` |
| `macos-amd64` | `macos-15-intel` | `DockShelf-macos-amd64.dmg` |
| `macos-arm64` | `macos-15` | `DockShelf-macos-arm64.dmg` |

除通用 DEB 外，安装包都包含 Python。Windows 安装包未配置代码签名，macOS 应用未配置 Developer ID 签名和公证。系统可能限制运行。首次在各平台安装后，请验证本机 Docker 连接、窗口恢复、导入导出和私有仓库访问。

## 下载和校验

公开仓库中，特定版本的直接下载地址示例如下。将 `OWNER/dockshelf` 替换为对应仓库路径。私有仓库请先登录有读取权限的 GitHub 账号。

```text
https://github.com/OWNER/dockshelf/releases/download/v1.8.0/DockShelf-windows-amd64.exe
https://github.com/OWNER/dockshelf/releases/latest/download/DockShelf-windows-amd64.exe
```

从同一发布页下载 `SHA256SUMS` 到安装包所在目录。Linux 可执行 `sha256sum --check --ignore-missing SHA256SUMS`。macOS 用 `shasum -a 256 DockShelf-macos-arm64.dmg`，Windows PowerShell 用 `Get-FileHash .\DockShelf-windows-amd64.exe -Algorithm SHA256`，与清单中对应文件的值比对。各平台请按实际文件名替换。

## 发布权限与排错

1. **看不到工作流**　确认 GitHub Actions 已启用，仓库策略允许使用 GitHub 官方 Actions，并确认默认分支存在 `.github/workflows/build.yml`。
2. **构建失败**　查看对应平台的构建日志。每个任务核对 Python 架构、运行单元测试、构建安装包，再执行无窗口自检和文件校验。各平台独立运行。任务间通过保留一天的 Actions Artifacts 传递文件，正常下载入口是 Releases。
3. **发布失败**　只有 `main` 分支的发布任务申请 `contents: write`，使用 GitHub 自动生成的 `GITHUB_TOKEN`。检查仓库及组织权限、版本标签规则和不可变发布设置。手动创建的同名 Release、指向其他提交的未关联标签和不可变 Release 均不会被覆盖。无需把个人访问令牌写入仓库。
4. **重新发布**　以当前 `main` 运行手动构建。旧提交的工作流不会回写新的发布结果。下载中转文件失败时，可以选择目标重新构建。

## 本地构建

在对应系统和架构使用 Python 3.12 执行 [构建脚本](../packaging/build.py)。它会创建临时虚拟环境，安装 [构建依赖](../packaging/requirements-build.txt)，输出到 `dist/`。本地打包不会发布。

- Ubuntu 24.04 需要 [系统依赖](../packaging/setup_linux.sh) 和系统自带的 Python。安装依赖后执行 `/usr/bin/python3 packaging/build.py linux-arm64`。
- Windows 需要对应架构的 CPython、Inno Setup 6.3+、.NET Framework 和 WebView2。执行 `python -X utf8 packaging/build.py windows-amd64`。若找不到编译器，可设置 `ISCC` 为 `ISCC.exe` 完整路径。
- macOS 需要原生 Python 3.12 和 Xcode Command Line Tools。执行 `python3.12 packaging/build.py macos-arm64`。

可将示例中的目标换成表格中与本机匹配的名称，或省略目标自动识别。
