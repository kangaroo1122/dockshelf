# 构建与发布

[GitHub Actions](../.github/workflows/build.yml) 在推送到 `main` 时自动构建 Windows、macOS 和 Linux 的 AMD64、ARM64 安装包。单独构建某个平台时，打开 **Actions → DockShelf installers → Run workflow**，选择分支和目标平台。

只有 `main` 分支会发布到 GitHub Releases。版本号取自 [`VERSION`](../dockshelf/__init__.py)。同一版本重新构建时，只更新本次成功生成的安装包，保留其他平台的文件和原有版本标签。发布新版本前请先更新版本号。

## 本地构建

使用与目标系统和架构匹配的 Python 3.12，在项目根目录运行 [构建脚本](../packaging/build.py)。

| 平台 | 构建依赖 | 命令 |
| --- | --- | --- |
| Windows | Inno Setup 6.3+、WebView2。x64 使用 .NET Framework，ARM64 需要 Git，构建脚本会打包 .NET 10 桌面运行时 | `python -X utf8 packaging/build.py` |
| macOS | Xcode Command Line Tools | `python3.12 packaging/build.py` |
| Linux | 系统 Python、GTK 3、WebKitGTK 4.1 等，Ubuntu 可用 [安装脚本](../packaging/setup_linux.sh) 准备依赖 | `/usr/bin/python3 packaging/build.py` |

构建脚本会安装 [Python 依赖](../packaging/requirements-build.txt) 并运行测试。安装包和校验文件 `SHA256SUMS` 保存在 `dist/`。
