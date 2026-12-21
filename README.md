# 镜仓 DockShelf

镜仓是一款用于管理本地 Docker 镜像和远程镜像仓库的桌面应用，支持 Windows、macOS 和 Linux。重新打开应用时，会回到上次选择的本地 Docker 或远程仓库。

[![本地镜像列表，展示智能分组、旧版标签和平台架构](docs/screenshots/local.png)](docs/screenshots/local.png)

## 主要功能

- 按名称、标签、镜像 ID 或架构搜索，按项目、仓库或平台分组。
- 根据镜像创建时间标记旧版标签，支持批量删除和清理悬空镜像。
- 批量导入、导出 TAR 文件，可设置默认导出目录和同名文件处理方式。
- 连接 Harbor、Docker Hub 和 Registry V2 仓库，按平台拉取镜像、推送本地镜像或跨仓库复制。

远程仓库默认显示每个镜像最新的 3 个标签。需要更早的版本时，可用「查找远程标签」搜索镜像路径或标签名。

仓库连接默认使用 HTTPS，支持指定私有 CA 证书。连接仅提供 HTTP 的仓库时，请填写完整的 `http://` 地址，登录前需确认明文传输风险。

| 远程仓库与本地镜像对比 | 按平台批量导出 |
| :---: | :---: |
| [![远程镜像的标签、架构及本地同步状态](docs/screenshots/remote.png)](docs/screenshots/remote.png) | [![选择导出平台并预览重名文件的自动编号](docs/screenshots/export-remote.png)](docs/screenshots/export-remote.png) |

## 下载

在 [GitHub Releases](https://github.com/kangaroo1122/dockshelf/releases/latest) 选择对应系统的 AMD64 或 ARM64 安装包。管理本地镜像需要 Docker CLI 和运行中的 Docker 服务。

镜仓每天首次启动时检查更新，发现新版后会在「设置」上显示红点。可在「设置」中查看更新内容、下载新版本或关闭自动检查。下载期间可继续管理镜像，点击右上角的进度即可返回更新窗口。安装包通过 SHA-256 校验后，点击「立即安装」即可开始安装。
