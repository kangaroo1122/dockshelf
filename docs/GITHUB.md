# 用 GitHub Actions 构建并发布镜仓

## 首次推送

在 GitHub 创建空仓库，使用 `main` 作为默认分支。在本地项目根目录执行以下命令，将示例地址换成仓库的克隆地址。如果已经设置了 `origin`，只需执行第二条命令。

```bash
git remote add origin https://github.com/OWNER/dockshelf.git
git push -u origin main
```

在 [Actions → DockShelf installers](https://github.com/kangaroo1122/dockshelf/actions/workflows/build.yml) 查看构建进度。发布成功后，打开 **Releases**，从对应版本的 **Assets** 下载安装包。页面中的 Source code 是 GitHub 生成的源码归档。

## 构建与版本

推送 `main` 会自动构建六个目标。要补发单个平台，进入 **Actions → DockShelf installers → Run workflow**，选择 `main` 和对应目标。选择 `all` 会构建全部平台。手动选择其他分支时只构建，不写入 Releases。

[工作流](../.github/workflows/build.yml)使用 [GitHub 托管节点](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)，无需配置自托管机器。私有仓库运行会消耗账号的 Actions 额度。

| 目标 | 托管节点 | Release 文件 |
| --- | --- | --- |
| `linux-amd64` | `ubuntu-24.04` | `dockshelf_amd64.deb`、`dockshelf-linux-amd64.tar.gz` |
| `linux-arm64` | `ubuntu-24.04-arm` | `dockshelf_arm64.deb`、`dockshelf-linux-arm64.tar.gz` |
| Linux 通用包 | 任一 Linux 任务 | `dockshelf_all.deb` |
| `windows-amd64` | `windows-2025` | `DockShelf-windows-amd64.exe` |
| `windows-arm64` | `windows-11-arm` | `DockShelf-windows-arm64.exe` |
| `macos-amd64` | `macos-15-intel` | `DockShelf-macos-amd64.dmg` |
| `macos-arm64` | `macos-15` | `DockShelf-macos-arm64.dmg` |

### 同一版本重新构建

发布版本取自 [`dockshelf/__init__.py`](../dockshelf/__init__.py) 中的 `VERSION`。例如 `1.8.0` 对应发布页 `DockShelf v1.8.0` 和标签 `v1.8.0`。发布新版本时修改 `VERSION` 并推送即可，无需手动创建标签。

第一次发布时，即使部分平台构建失败，也会发布成功的安装包。全部失败时不创建空 Release。同版本重新构建时，只替换本次成功生成的文件，其余平台保留上次成功的安装包。两个 Linux 任务都成功时，通用包 `dockshelf_all.deb` 取自 AMD64 任务。每个版本的 `SHA256SUMS` 覆盖该版本全部安装包。

**同一个 Release 中的安装包可能来自不同提交。** 版本标签指向首次发布的提交，后续补发不会移动标签。要确认某个平台是否已包含最近的修复，请核对发布说明中的构建提交和文件列表。需要从版本标签准确复现新代码时，请递增版本号。

## 下载和校验

以下以 Windows x64 安装包为例。第一条链接指向指定版本，第二条指向最新发布。将 `OWNER/dockshelf` 换成实际仓库路径。下载私有仓库的附件前，请先登录有读取权限的 GitHub 账号。

```text
https://github.com/OWNER/dockshelf/releases/download/v1.8.0/DockShelf-windows-amd64.exe
https://github.com/OWNER/dockshelf/releases/latest/download/DockShelf-windows-amd64.exe
```

从同一发布页下载 `SHA256SUMS` 到安装包所在目录。Linux 可执行 `sha256sum --check --ignore-missing SHA256SUMS`。macOS 用 `shasum -a 256 DockShelf-macos-arm64.dmg`，Windows PowerShell 用 `Get-FileHash .\DockShelf-windows-amd64.exe -Algorithm SHA256`，与清单中对应文件的值比对。各平台请按实际文件名替换。

## 本地构建

在目标系统上使用对应架构的 Python 3.12。[构建脚本](../packaging/build.py)默认创建临时虚拟环境，安装[构建依赖](../packaging/requirements-build.txt)，运行测试并将安装包和 `SHA256SUMS` 写入 `dist/`。本地构建不会发布。

| 平台 | 构建环境 | 命令示例 |
| --- | --- | --- |
| Ubuntu 24.04 | 使用系统 Python，先运行 `sudo bash packaging/setup_linux.sh` 安装[系统依赖](../packaging/setup_linux.sh) | `/usr/bin/python3 packaging/build.py linux-arm64` |
| Windows x64 | x64 版 CPython、Inno Setup 6.3+、WebView2 和 .NET Framework | `python -X utf8 packaging/build.py windows-amd64` |
| Windows ARM64 | ARM64 版 CPython、Inno Setup 6.3+、WebView2 和 Git | `python -X utf8 packaging/build.py windows-arm64` |
| macOS | 原生 Python 和 Xcode Command Line Tools | `python3.12 packaging/build.py macos-arm64` |

可省略命令末尾的目标名称，让脚本自动识别。显式传入目标时，脚本会检查它是否与当前 Python 的系统和架构相符。例如在 Windows ARM64 上构建原生安装包，必须使用 ARM64 版 Python。若找不到 Inno Setup 编译器，可将环境变量 `ISCC` 设为 `ISCC.exe` 的完整路径。

### Windows ARM64 依赖

Windows ARM64 使用 CoreCLR。构建时，pip 通过 Git 安装[依赖清单](../packaging/requirements-build.txt)中指定提交的 pywebview，以兼容 WinForms 目录选择器和 WebView2。[运行时打包脚本](../packaging/windows_runtime.py)从微软下载 ARM64 版 .NET 10 运行时和 Windows 桌面运行时，校验 SHA-512 后放入应用的 `dotnet` 目录。构建机需要能访问 GitHub 和 `builds.dotnet.microsoft.com`。

安装包自带这套运行时。直接执行 `python main.py` 时使用系统安装的 ARM64 版 .NET 10 桌面运行时，版本要求见[运行时配置](../dockshelf/windows.runtimeconfig.json)。

## 构建检查与安装验证

各平台都会运行单元测试和打包后程序的 `--self-test`。Windows 在生成安装程序前检查 WinForms 能否加载，macOS 用 `lipo` 检查可执行文件的架构并在生成 DMG 后执行 `hdiutil verify`。Linux 检查 DEB 的架构。自检不打开窗口，也不需要连接 Docker。

若 Windows 构建在 `test_process_lock_and_recovery_after_crash` 失败，可激活与目标架构一致的 Python 3.12 虚拟环境，在项目根目录运行 `python -m unittest -v tests.test_instance`。这项测试检查程序运行时能否阻止重复启动，以及异常退出后能否立即重开。

安装后可按以下场景检查实际桌面行为。Windows 安装包未配置代码签名，macOS 应用未配置 Developer ID 签名和公证。

| 检查项 | 预期结果 |
| --- | --- |
| Windows 快捷方式 | 首次安装时默认勾选创建桌面快捷方式。取消勾选后，开始菜单仍能启动镜仓 |
| 重复启动 | 在搜索框输入关键词，最小化后再次启动。应只有一个主窗口，原来的搜索条件仍在 |
| 窗口状态 | 分别以普通、最大化和全屏状态关闭后重新打开，检查窗口状态和普通窗口尺寸 |
| 文件选择与传输 | 在设置中选择导出目录，导出测试镜像并检查 TAR 文件。选择可信归档验证导入，使用私有仓库时再测试连接 |

## 发布权限与排错

- **看不到工作流**　确认 GitHub Actions 已启用，仓库策略允许使用 GitHub 官方 Actions，并确认默认分支存在 `.github/workflows/build.yml`。
- **构建失败**　打开对应平台的构建日志。Windows 和 macOS 的自检失败会显示 `Desktop self-test` 错误摘要，完整异常在该步骤的日志中。Windows ARM64 下载失败时，分别检查 Git 依赖和微软运行时的下载日志。
- **发布失败**　只有 `main` 分支的发布任务申请 `contents: write`，使用 GitHub 自动生成的 `GITHUB_TOKEN`。检查仓库及组织权限、版本标签规则和不可变发布设置。手动创建的同名 Release、指向其他提交的未关联标签和不可变 Release 均不会被覆盖。
- **修复后仍拿到旧包**　请基于当前 `main` 重新构建目标平台。[发布脚本](../packaging/release.py)会跳过落后于 `main` 的提交。用于任务间传递文件的 Actions Artifacts 只保留一天，过期后可重新构建。
