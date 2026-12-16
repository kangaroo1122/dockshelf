# 构建与发布

推送到 `main` 时，[GitHub Actions](../.github/workflows/build.yml) 会跳过只涉及 Markdown、`docs/` 或 `.gitignore` 的改动。其他推送默认只运行单元测试。

发布新版本时，修改 [`VERSION`](../dockshelf/__init__.py) 并推送。整次推送前后的版本号不同时，工作流会测试并构建 Windows、macOS 和 Linux 的 AMD64、ARM64 安装包，按版本发布到 GitHub Releases。

如需补发，在 **Actions → DockShelf installers → Run workflow** 中选择 `main` 和目标平台，或用 `all` 构建全部平台。同版本只更新本次成功构建的安装包。手动选择其他分支时只构建，不发布。

## 本地构建

使用与目标系统和架构匹配的 Python 3.12，在项目根目录运行 [构建脚本](../packaging/build.py)。

| 平台 | 构建依赖 | 命令 |
| --- | --- | --- |
| Windows | Inno Setup 6.3+、WebView2。x64 使用 .NET Framework，ARM64 需要 Git，构建脚本会打包 .NET 10 桌面运行时 | `python -X utf8 packaging/build.py` |
| macOS | Xcode Command Line Tools | `python3.12 packaging/build.py` |
| Linux | 系统 Python、GTK 3、WebKitGTK 4.1 等，Ubuntu 可用 [安装脚本](../packaging/setup_linux.sh) 准备依赖 | `/usr/bin/python3 packaging/build.py` |

构建脚本会安装 [Python 依赖](../packaging/requirements-build.txt) 并运行测试。安装包和校验文件 `SHA256SUMS` 保存在 `dist/`。

macOS 构建会为应用和 DMG 安装包分别进行 ad-hoc 签名并验证。安装包未经 Apple 公证，首次打开时系统可能会提示无法验证开发者。
