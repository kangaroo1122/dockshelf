# 用 CNB 构建镜仓安装包

## 第一次推送

在 CNB 新建空仓库，启用云原生构建。在项目根目录把下面的示例地址替换成仓库页面的克隆地址，再执行这两条命令。已配置 `origin` 时可以直接执行第二条。

```bash
git remote add origin https://cnb.cool/your-org/dockshelf.git
git push -u origin main
```

[流水线](../.cnb.yml)监听 `main`。推送后，进入仓库的构建记录，查看两条独立的 Linux 流水线。每条都在对应架构的 Ubuntu 24.04 容器里安装依赖、运行单元测试、构建原生包、启动无窗口自检、核对 DEB 架构和文件校验值。成功后才上传当前目标的文件。

Windows 和 macOS 通过 [手动按钮](../.cnb/web_trigger.yml)启动，未接入这四类节点时仍可测试 Linux。所有任务使用本机架构的 Python 3.12。目标名称描述运行镜仓的电脑，和要管理的 Docker 镜像架构相互独立。

| 系统和架构 | 触发方式 | 构建节点标签 | 主要安装文件 |
| --- | --- | --- | --- |
| Linux AMD64 | 推送 main | `cnb:arch:amd64` | `dockshelf_amd64.deb` |
| Linux ARM64 | 推送 main | `cnb:arch:arm64:v8` | `dockshelf_arm64.deb` |
| Windows AMD64 | Windows AMD64 按钮 | `windows` 和 `amd64` | `DockShelf-windows-amd64.exe` |
| Windows ARM64 | Windows ARM64 按钮 | `windows` 和 `arm64` | `DockShelf-windows-arm64.exe` |
| macOS Intel | macOS AMD64 按钮 | `mac` 和 `amd64` | `DockShelf-macos-amd64.dmg` |
| macOS Apple Silicon | macOS ARM64 按钮 | `mac` 和 `arm64` | `DockShelf-macos-arm64.dmg` |

Linux 同时提供带 Python 的 `dockshelf-linux-<架构>.tar.gz` 和依赖系统 Python 的 `dockshelf_all.deb`。Windows 和 macOS 的原生包均包含 Python。版本号在镜仓设置页显示。

## 下载与校验

在同一仓库的 OCI 制品库查找 `dockshelf-<系统>-<架构>:latest`。同一目标用固定文件名和标签，后续成功发布会更新该标签。各架构分别更新，若一次流水线失败，该目标的 `latest` 可能仍指向上次的包。需要确认具体构建时，请比对该次发布日志中的摘要。底层历史数据的保留由制品库管理。

发布脚本使用 CNB 提供的 `CNB_OCI_REGISTRY`、`CNB_REPO_SLUG_LOWERCASE`、`CNB_TOKEN_USER_NAME` 和 `CNB_TOKEN`。令牌经标准输入传给 ORAS，登录文件随临时目录清理。无需把个人令牌写进仓库。仅上传本次清单列出的安装文件和 `SHA256SUMS`。

在装有 [ORAS](https://oras.land/docs/installation/) 的电脑上，可复制发布日志最后的 `oras pull` 命令。在空目录里下载各目标，避免同名校验文件互相覆盖。私有仓库先运行 `oras login oci.cnb.cool`，按提示使用有权读取该制品的账号和令牌。下面以 AMD64 为例，请将 `your-org/dockshelf` 换成小写的完整仓库路径。

```bash
oras pull oci.cnb.cool/your-org/dockshelf/dockshelf-linux-amd64:latest
sha256sum --check SHA256SUMS
```

macOS 可用 `shasum -a 256 -c SHA256SUMS`。Windows 在 PowerShell 用 `Get-FileHash .\DockShelf-windows-amd64.exe -Algorithm SHA256` 与 `SHA256SUMS` 比对。

## 接入 Windows 和 macOS 节点

1. 根组织管理员打开“组织设置 → 构建节点”，新增 Runner。每个节点同时填写上表同一行的两个标签。只需接入要测试的平台。
2. 按 CNB 的连接指引在对应电脑上运行接入脚本。节点显示在线后，确认运行服务的账号可以直接执行下列构建工具。建议只在可信代码和受保护的分支上使用自托管节点。
3. 回到 `main` 分支页面，点击要测试的平台按钮。任务会检查 Python 架构，选错节点或 ARM64 节点使用了 x64 Python 时会在打包前停止。

**Windows** 需安装 Git、原生 CPython 3.12、Inno Setup 6.3+、.NET Framework 和 WebView2 Runtime。PowerShell 应能直接运行 `python`。编译器可放在常规安装位置或 PATH 中，也可设置 `ISCC` 为 `ISCC.exe` 的完整路径。ARM64 建议使用 Windows 11 ARM64，自动下载的 Windows ORAS 是 x64 版，仅上传工具依赖 x64 仿真。安装器按当前用户安装，附开始菜单入口和卸载程序。

**macOS** 需安装 Xcode Command Line Tools 和本机架构的 CPython 3.12，确保 `python3.12`、`git`、`lipo`、`ditto` 与 `hdiutil` 可用。DMG 包含 `DockShelf.app` 和“应用程序”快捷方式。构建时检查可执行文件架构并校验 DMG。

**签名与实机验证** 当前适合内部测试。Windows 未配置代码签名，macOS 未配置 Developer ID 签名和公证。系统可能限制运行。首次在新平台测试时，建议检查安装、查看本机镜像、导入导出、私有仓库证书和密码、全屏退出后重开。自动化自检只加载应用资源和桌面依赖。

## 本地复现和排错

使用与目标匹配的电脑。构建入口会创建临时虚拟环境，安装 [构建依赖](../packaging/requirements-build.txt)，成功后输出到 `dist/`。本机命令默认不登录或上传。

```bash
# Ubuntu 24.04 ARM64 示例，所需系统包见 packaging/cnb_linux.sh
python3 packaging/build.py linux-arm64
python3 packaging/publish_cnb.py linux-arm64 --dry-run
```

```powershell
# Windows AMD64
python -X utf8 packaging/build.py windows-amd64
```

```bash
# macOS Apple Silicon
python3.12 packaging/build.py macos-arm64
```

- **排队没有节点** 检查根组织节点在线状态、节点可用范围和两个标签的拼写。官方 Linux 节点与自托管节点使用不同的调度配置。
- **依赖下载失败** 检查 PyPI、Ubuntu 镜像源的访问。发布时优先使用 PATH 中的 ORAS，未安装时从 GitHub Releases 下载 ORAS 1.3.0 并核对固定 SHA-256。自托管节点可提前安装 ORAS 1.3.0。
- **发布失败** 查看上传日志，核查流水线的 OCI 写入权限。脚本只接受 `oci.cnb.cool`，校验失败、文件缺失或架构不符会中止发布。

有关节点和制品服务，请参阅 CNB 的[构建节点](https://docs.cnb.cool/zh/build/build-node.html)、[手动触发](https://docs.cnb.cool/zh/build/web-trigger.html)、[内置环境变量](https://docs.cnb.cool/zh/build/build-in-env.html)及 [OCI 制品](https://docs.cnb.cool/zh/artifact/oci.html)说明。
