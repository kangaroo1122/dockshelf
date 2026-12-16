# 镜仓 DockShelf

中文桌面应用，管理本机 Docker 镜像和远程镜像仓库。支持 TAR 直接上传、下载、按平台拉取、推送和跨仓库复制。界面资源随包提供。

## 跨平台构建

推送 `main` 后，GitHub Actions 使用托管节点为 Linux、Windows 和 macOS 分别构建 AMD64、ARM64 安装包。也可在 Actions 中手动选择单个平台。成功的安装包直接发布到 GitHub Releases，发布标签取自 [应用版本](dockshelf/__init__.py)，例如 `v1.8.0`。同版本重跑会更新同名文件，新版本会保留历史发布。

首次推送、手动构建和发布权限详见 [GitHub Actions 构建与发布说明](docs/GITHUB.md)。

## 安装

目标电脑需要图形桌面。管理本机镜像、拉取和推送还需要可运行的 Docker CLI 和 Docker 服务。请用日常登录用户启动应用。使用本机功能时，该用户应能直接执行 `docker image ls`。Linux 使用系统的 GTK 3、WebKitGTK 4.1 和 GObject Introspection。

在 GitHub 仓库的 Releases 中选择版本，从 Assets 下载与电脑对应的安装包。也可以使用本地 `dist` 目录的文件。安装包使用固定文件名，在应用右上角的“设置”中查看版本号。Ubuntu 24.04 ARM64 可优先选第一种。

| 文件 | 适用场景 |
| --- | --- |
| `dockshelf_arm64.deb` 或 `dockshelf_amd64.deb` | Ubuntu 24.04 对应架构桌面，自带 Python 运行时 |
| `dockshelf_all.deb` | Debian / Ubuntu 多架构通用包，包括 amd64 和 arm64。系统包管理器安装 Python 3.9 及以上版本、python3-gi 等依赖 |
| `dockshelf-linux-arm64.tar.gz` 或 `dockshelf-linux-amd64.tar.gz` | Ubuntu 24.04，无需管理员权限，自带 Python。适合已有 GTK 和 WebKitGTK 的桌面 |
| `DockShelf-windows-amd64.exe` 或 `DockShelf-windows-arm64.exe` | Windows 当前用户安装，需要 WebView2 和 .NET Framework |
| `DockShelf-macos-amd64.dmg` 或 `DockShelf-macos-arm64.dmg` | macOS Intel 或 Apple Silicon，将 DockShelf 拖入“应用程序” |

Windows 和 macOS 目前提供内部测试构建，尚待真机验证。两者都自带 Python。Windows 未配置代码签名，macOS 未配置 Developer ID 签名和公证。

以下以 Ubuntu 24.04 ARM64 为例。在安装包所在目录打开终端，安装内置 Python 的版本。

```bash
sudo apt install ./dockshelf_arm64.deb
```

使用通用包时，把上面的文件名换为 `dockshelf_all.deb`。两种 deb 的包名相同。安装完成后在应用菜单搜索“镜仓”或执行 `dockshelf`。卸载命令为 `sudo apt remove dockshelf`。

如果要按当前用户安装，解压压缩包后运行安装脚本。也可以直接运行解压目录下的 `./dockshelf/dockshelf`。

```bash
tar -xzf dockshelf-linux-arm64.tar.gz
cd dockshelf-linux-arm64
./install-user.sh
~/.local/bin/dockshelf
```

用户版卸载命令为 `~/.local/opt/dockshelf/install-user.sh --uninstall`。卸载保留个人设置与导出的镜像。用户版和系统版使用同一个桌面入口，建议只安装一种。

如目标电脑离线，需提前备好 Docker 与桌面依赖。可在联网的 Ubuntu 24.04 上先安装 `gir1.2-gtk-3.0 gir1.2-webkit2-4.1 libgirepository-1.0-1 xdg-utils`。轻量通用包还需 `python3 python3-gi`。

## 使用

- 关闭主窗口后，下一次启动会恢复全屏、最大化或普通窗口状态。普通窗口会记住上次的宽度和高度。使用右上角的全屏按钮或按 `F11` 即可切换全屏。
- 启动时读取本地 Docker Unix 套接字或 Windows 命名管道。远程 SSH 和 TCP 上下文会被拒绝。Docker 服务启动或上下文改变后，点击“刷新”。
- 按 `Ctrl+K` 或 `Ctrl+F` 搜索名称、标签、镜像 ID 或平台架构。例如输入 `redis arm64` 可筛选名称匹配且包含 ARM64 平台的镜像。多个搜索词用空格分开，`Esc` 清空。单击列名排序，`Ctrl+R` 刷新。macOS 使用 Command 键。
- 表格按镜像引用显示。同一镜像可能有多个标签。顶部数量和总大小按完整 ID 去重，大小按 Docker 列表估算，共享层可能重复计入。单击镜像 ID 旁的按钮复制完整 ID。
- “平台 / 架构”列显示镜像的操作系统、CPU 架构和可选变体，例如 `linux/amd64`、`linux/arm64`、`linux/arm/v7`。单击表头可以排序。无法读取平台信息时显示“未知”，不会用当前电脑的架构代替。
- 镜仓通过本机 Docker Unix 套接字或 Windows 命名管道只读查询本地可用的平台。Windows 通过 Docker CLI 转发请求。多平台清单不可用时使用 [docker image inspect](https://docs.docker.com/reference/cli/docker/image/inspect/) 返回的默认平台。查询不会访问远程镜像仓库。
- 搜索框下方的“智能分组”会根据本机镜像名称自动生成分组。带项目路径的镜像按项目归组，例如 `seres-two/quality-statistics-job` 属于 `seres-two`。常见无项目路径的镜像会按内置名称表归到数据库、缓存、开发环境等类别，其他镜像按共同前缀或名称归组。用途分类仅作筛选参考。整个过程都在本机完成，不更改 Docker 标签。
- 点击分组栏左侧的下拉框可切换到“名称前缀”“仓库地址”“镜像名称”或“平台架构”。名称前缀取同一项目内镜像名中第一个短横线、点或下划线前的字段，例如 `seres-two/quality-job` 和 `seres-two/quality-api` 归入 `seres-two/quality…`。仓库地址保留端口，未指定地址时按 `docker.io` 归类。按镜像名称分组时会合并显示同名镜像的各个标签。
- 按“平台架构”分组时，多平台镜像会出现在对应的每个分组里，在“全部”中每个镜像引用只显示一次。筛选平台只影响列表，导出和删除仍按完整镜像引用操作。
- 点击组名筛选，或按 `Ctrl+G` 搜索分组，回车选择第一项。分组可以与文字搜索、旧版标签等条件叠加。组名旁的数字是当前条件下匹配的列表行数。选择“全部”可取消分组限制。刷新时保留仍存在的分组，成功导入后重置筛选。全选仅作用于筛选结果，清理悬空镜像仍作用于整个 Docker 服务。
- 点击顶部“旧版标签”计数或从筛选框选择“旧版标签”，可搜索、全选和批量删除较早创建的标签。将鼠标悬停在“旧版”标记上可查看同仓库中较新的标签和时间，删除确认窗口也会显示对比。只标记和筛选，始终需要手动确认才能删除。
- 镜仓按完整仓库名分组，使用 Docker 列表中的创建时间（本地时区显示，精确到秒）。每组中创建时间早于本地最新镜像的标签会标为“旧版”。同秒并列最新的标签全部保留。悬空镜像、无标签镜像、时间未知或为零的镜像不参与比较。多个标签指向同一个镜像时，它们具有相同的创建时间。
- 比较涵盖同仓库的所有标签，包括 `latest`、开发分支和不同变体。标记只表示创建时间较早，不能据此判断业务版本是否过期。这里采用[镜像元数据的创建时间](https://github.com/opencontainers/image-spec/blob/main/config.md#properties)，与本地拉取时间、打标签时间无关。[可复现构建](https://docs.docker.com/build/ci/github-actions/reproducible-builds/)也可能指定固定的时间戳。
- 勾选一项或多项后，点击“导出”或“删除”。表头复选框全选所有符合筛选条件的项目，包含其他页。修改搜索或筛选时会清空选择。行尾按钮只操作该行。
- 设置中可选择默认导出目录和重名方式。默认导出到当前用户的主目录。导出窗口里临时更改目录不会改动默认设置。不存在的目录会在实际导出时创建。
- 点击“导入”或按 `Ctrl+O`，从系统文件选择器中选择一个或多个镜像归档。默认打开设置中的导出目录。确认后依次执行 [docker image load](https://docs.docker.com/reference/cli/docker/image/load/)，完成后按文件列出导入结果并自动刷新列表。成功导入后清空搜索与筛选。导入不会启动容器。
- 导入适用于镜仓导出或 Docker 保存的 tar 包，也可选择 gzip、bzip2、xz 或 zstd 压缩的归档。普通 `.tar` 中有可读的 `manifest.json` 时会预览标签，标出本机列表及同批文件中重复的标签。压缩包等无法预览的归档由 Docker 在导入时识别。请只导入可信文件，同名标签可能改为指向后导入的镜像。
- 每项通过 [docker image save](https://docs.docker.com/reference/cli/docker/image/save/) 保存为独立 tar 包。文件名仅取仓库名的最后一段。例如 `seres-two/quality-statistics-job:2.0.12` 导出为 `quality-statistics-job.tar`。无仓库名的镜像采用 ID 前 12 位。归档中的标签保持不变。
- 默认覆盖已有同名文件，预览中会标注“将覆盖”。仅在新归档成功写完后替换旧文件，需留出相应空间。可在设置中改为自动编号，重名时依次添加 ` (1)`、` (2)`。同批重名、目标为目录或符号链接时也会自动编号。导出后可用 `docker image load -i quality-statistics-job.tar` 恢复。
- 删除前列出镜像引用，按标签逐项执行 `docker image rm`，无标签时按 ID 或摘要引用处理。不强制删除，遇到占用等冲突会报告失败项。
- “清理悬空镜像”在确认后执行 [docker image prune -f](https://docs.docker.com/reference/cli/docker/image/prune/)，范围为本地 Docker 的所有可清理悬空镜像，不受搜索条件影响。Docker 决定最终清理范围并报告释放的空间。没有悬空镜像时该按钮禁用。
- Linux 导出设置保存在 `~/.config/dockshelf/settings.json`，窗口状态单独保存在同目录的 `window.json`，支持 `XDG_CONFIG_HOME`。Windows 配置目录为 `%APPDATA%\dockshelf`，macOS 为 `~/Library/Application Support/dockshelf`。

## 远程仓库

启动后默认进入本地 Docker。在左上角打开“仓库管理”，点击“添加仓库”。填写连接名称和地址，可先测试连接，再保存并打开。通过左上角下拉框切换本机和多个远程仓库。“移除连接”仅移除本机连接和保存的凭据。

| 类型 | 填写方式 |
| --- | --- |
| Registry V2 | 填写主机及可选端口，例如 `https://registry.example.com:5443`。默认读取仓库目录。目录受限时可指定一个或多个完整路径，例如 `team/api, team/web` |
| Harbor | 填写 Harbor 地址和项目名。使用 Harbor API v2.0 读取项目下的镜像及标签推送时间。传输使用 Registry V2 |
| Docker Hub | 选择 Docker Hub 类型，填写 `library/nginx` 或 `myteam/app` 等路径。公开仓库可匿名访问。需要登录时填写用户名和个人访问令牌 |

- 仓库地址默认使用 HTTPS，每个仓库可以独立设置证书验证方式。HTTP 仅限匿名测试使用。登录支持用户名加密码或令牌，支持 Basic 和同源 Bearer 认证，Docker Hub 另支持官方认证域名。自定义跨域登录、网页登录和云厂商专用鉴权暂未适配。
- 默认仅本次会话使用密码或令牌。勾选记住密码后，Windows 使用凭据管理器，macOS 使用钥匙串，Linux 使用 Secret Service（需要 `gir1.2-secret-1`）。仓库配置与导出设置分开保存在同目录的 `registries.json`，不包含密码或令牌。
- 新连接默认只读。上传 TAR、从本机推送和作为复制目标都需要勾选“允许写入”，并具备仓库授予的读取和推送权限。填写项目后，写入范围限定在该项目内。程序不提供远程删除或垃圾回收。
- 镜像详情每批读取最多 36 个标签。点击“加载更多”继续，或用“查找远程标签”匹配镜像路径或标签。上方搜索框、分组、旧版标记和统计仅针对已加载项。标签顺序来自仓库，第一批不保证包含全部新标签。部分标签读取失败时可点击“查看异常”。
- 创建时间来自镜像配置或清单中的创建时间注解。多平台镜像取各平台中最晚的已知时间，平台时间不全时显示未知。推送时间单独显示，取决于仓库接口。创建时间未知的标签不参与旧版比较。镜像层大小是各平台层及配置大小的合计。
- 本地状态根据相同镜像引用的清单摘要、配置摘要和本地平台计算。本机 Docker 不可用时显示“无法对比”。点击状态查看完整摘要和支持的平台，旁边按钮可复制清单摘要。摘要信息不足时使用“待核对”。
- 远程“导入”从本地选择一个或多个 Docker save 归档。可修改每项的目标路径和标签，检查目标后逐项确认。重名默认跳过。若确认后远端标签已变更，镜仓会在提交清单前再次检查并停止该项。仓库接口不保证检查和写入之间的原子性。
- 远程“导出”可为每项选择一个平台并直接生成 Docker TAR，沿用本地导出命名、覆盖和编号设置。远程“拉取”会把选定平台的归档载入本机 Docker，覆盖已有本地标签前同样需要确认。设置中可指定默认平台。按平台分组时优先使用所选分组。自动选择或目标平台不可用时，依次尝试 Docker 引擎平台、本机 CPU 对应的 Linux 平台和列表中的首个平台。传输前还可逐项调整。
- 本地“推送”先生成临时归档再上传，不需要给本地镜像重新打标签。多平台本地归档有多个候选时，请先导出 TAR，再通过远程“导入”选择具体条目。远程“复制”保留原始清单和全部平台，可在不同仓库间传输，也可改为同一仓库的其他标签。
- 远程浏览、TAR 直接导入导出、跨仓库复制无需运行本地 Docker。只在本机临时目录或导出目录暂存传输所需数据，请预留足够空间。导入和导出支持 SHA-256 的 Docker V2 / OCI 镜像、普通或 gzip 镜像层和带 `manifest.json` 的 Docker save 归档。纯 OCI 布局归档和 zstd 层暂不支持直接转换。TAR 导入会重新压缩镜像层，清单摘要可能变化。需要保持原始摘要时使用跨仓库复制。

### 私有仓库与自签证书

在“仓库管理”中添加或编辑 HTTPS 仓库，选择“证书验证”，然后点击“测试连接”。保存后，浏览、拉取、推送、复制及 TAR 直接传输均使用对应仓库的设置。已保存的旧版连接默认沿用系统验证。

| 选项 | 使用说明 |
| --- | --- |
| 系统默认（推荐） | 使用操作系统信任的 CA，验证服务器证书链和域名或 IP |
| 指定 CA 证书 | 内部 CA 签发的证书请选择签发机构的公开 CA 证书。服务器直接使用自签证书时请选择该服务器的公开证书。镜仓仅使用选中的证书作为此仓库的信任来源，仍会核对地址和有效期 |
| 跳过证书验证 | 仅用于临时测试。勾选风险提示后才可使用。此模式不会核实服务器身份，可能导致凭据和镜像被截获或篡改。保存后该连接会一直显示“未验证证书”，测试结束请恢复验证 |

支持 PEM 和 DER 格式（常用扩展名为 `.crt`、`.pem`、`.cer`、`.der`），最大 1 MB。PEM 文件可以包含多张公开证书，界面显示首张的 SHA-256 指纹。请通过可信渠道核对指纹，勿选择私钥。保存时把公开证书副本写入本机仓库配置。无需保留原文件，证书轮换后可点击“更换证书”。改回系统默认并保存会移除该副本。

这些设置只对当前连接的仓库地址生效，不修改系统或 Docker 的证书信任。跨域认证服务及镜像层下载发生跨域跳转时仍使用系统校验。HTTP 地址不使用证书设置。

## 从源码运行与构建

Linux 桌面安装 Python 3.9+、python3-gi、gir1.2-gtk-3.0、gir1.2-webkit2-4.1 和 xdg-utils 后运行 `python3 main.py`。制作 deb 还需要 dpkg 和 desktop-file-utils。常规构建更新通用包，加 `--native` 会自动重新构建当前架构的程序和全部三种包。所有选定的包构建成功后再更新 `dist`，移除对应旧版文件并重算 `SHA256SUMS`。Debian 包内部保留版本信息供系统识别升级。

```bash
python3 -m unittest
python3 packaging/build_linux.py
```

完整安装包使用原生 Python 3.12。在目标系统执行 `python3 packaging/build.py`（Windows 使用 `python -X utf8 packaging/build.py`），脚本自动识别平台并在临时环境中安装构建依赖。各系统工具要求和测试命令见 [GitHub Actions 构建说明](docs/GITHUB.md)。从源码运行 Windows 或 macOS 版时，先在虚拟环境使用 `python -m pip install -r packaging/requirements-build.txt` 安装依赖，再运行 `python main.py`。

## 额外验证

- `python3 -m tests.window_smoke` 在 Linux 桌面使用临时配置，多次关闭并重新打开测试窗口，检查尺寸、最大化、全屏及退出全屏后的状态。
- `python3 -m tests.cli_isolated` 使用真实 Docker CLI 和临时 Unix 套接字上的模拟服务，验证多平台清单、架构回退、批量删除、清理和镜像导入。
- `python3 -m tests.gui_smoke /tmp/dockshelf-ui --fixture` 在 Linux 桌面启动隔离的模拟数据窗口，检查架构显示和排序、分组和旧版筛选、搜索、选择、导入、导出、删除和清理。需要截图时可设置 `GDK_BACKEND=x11`。
- `python3 -m tests.real_export` 从本机 Docker 读取第一项带标签镜像，导出两份到临时目录并检查归档。需要相应临时磁盘空间，不会删除或修改 Docker 镜像。

- 安装 Ubuntu 的 `docker-registry` 或将环境变量 `REGISTRY_BIN` 指向可执行文件，用 `python3 -m tests.registry_live` 验证临时仓库间的数据传输。安装 OpenSSL 后，使用 `python3 -m tests.gui_smoke /tmp/dockshelf-remote --fixture --registry` 运行远程界面和自签证书测试。测试仓库仅监听本机，使用合成镜像，本机 Docker 边界由模拟对象替代。
