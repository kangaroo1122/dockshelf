# 镜仓 DockShelf

镜仓是一款中文 Docker 镜像管理工具，支持搜索、分组、批量导出和删除本机镜像。连接 Harbor、Docker Hub 或 Registry V2 仓库后，还可以按平台拉取镜像、直接上传或下载 TAR 文件，以及跨仓库复制镜像。

## 下载与安装

在 [GitHub Releases](https://github.com/kangaroo1122/dockshelf/releases) 中打开所需版本，从 **Assets** 下载与操作系统和处理器架构匹配的文件。本地构建的安装包位于 `dist/`。安装包文件名不带版本号，打开镜仓后可在右上角的“设置”中查看版本。

| 平台 | 安装包 | 说明 |
| --- | --- | --- |
| Windows x64 | `DockShelf-windows-amd64.exe` | 使用系统的 .NET Framework 和 WebView2 |
| Windows ARM64 | `DockShelf-windows-arm64.exe` | 自带 ARM64 版 .NET 10 桌面运行时，需要 WebView2 |
| macOS Apple Silicon | `DockShelf-macos-arm64.dmg` | 适用于 Apple 芯片的 Mac |
| macOS Intel | `DockShelf-macos-amd64.dmg` | 适用于 Intel 芯片的 Mac |
| Ubuntu 24.04 | `dockshelf_arm64.deb` 或 `dockshelf_amd64.deb` | 按本机架构选择，通过系统包管理器安装 |
| Debian / Ubuntu | `dockshelf_all.deb` | 通用包，由系统包管理器安装 Python 3.9+、python3-gi 等依赖 |
| Ubuntu 24.04 当前用户安装 | `dockshelf-linux-arm64.tar.gz` 或 `dockshelf-linux-amd64.tar.gz` | 已有 GTK 和 WebKitGTK 时，无需管理员权限 |

除 `dockshelf_all.deb` 外，安装包都自带 Python。管理本机镜像、拉取和推送需要 Docker CLI 和运行中的 Docker 服务。请用日常登录账号执行 `docker image ls` 确认可以访问本机 Docker。只浏览远程仓库、直接上传或下载 TAR、跨仓库复制时，无需启动本机 Docker。

### Windows

运行安装程序后，可在开始菜单搜索 `DockShelf`。首次安装时默认勾选“创建桌面快捷方式”（Create a desktop shortcut），不需要时可取消勾选。如果旧版没有创建桌面图标，运行新版安装程序时勾选该项即可。

镜仓安装在当前用户目录下，默认启动路径是 `%LOCALAPPDATA%\Programs\DockShelf\DockShelf.exe`。Windows 安装包尚未配置代码签名。

### macOS

打开 DMG，将 `DockShelf.app` 拖入“应用程序”，然后从“应用程序”启动。当前构建尚未配置 Developer ID 签名和公证，系统可能限制首次打开。

### Linux

Linux 桌面需要 GTK 3、WebKitGTK 4.1 和 GObject Introspection。以下以 Ubuntu 24.04 ARM64 为例，在下载目录执行安装命令。

```bash
sudo apt install ./dockshelf_arm64.deb
```

使用通用包时，将文件名换成 `dockshelf_all.deb`。两个 DEB 使用相同的包名。安装后在应用菜单搜索“镜仓”或执行 `dockshelf`，卸载时执行 `sudo apt remove dockshelf`。

如果只为当前用户安装，解压后运行安装脚本。也可以跳过安装，直接运行解压目录下的 `./dockshelf/dockshelf`。

```bash
tar -xzf dockshelf-linux-arm64.tar.gz
cd dockshelf-linux-arm64
./install-user.sh
~/.local/bin/dockshelf
```

用户版卸载命令为 `~/.local/opt/dockshelf/install-user.sh --uninstall`。卸载保留个人设置与导出的镜像。用户版和系统版使用同一个桌面入口，建议只安装一种。

离线安装前请备好需要的 Docker 组件和桌面依赖。Ubuntu 24.04 可提前安装 `gir1.2-gtk-3.0 gir1.2-webkit2-4.1 libgirepository-1.0-1 xdg-utils`，通用包还需要 `python3 python3-gi`。

## 启动与窗口

Windows、macOS 和 Linux 都采用单实例模式。再次启动镜仓时，程序会尝试唤起已有窗口，保留当前搜索条件和已选镜像。正在进行的导入、导出等任务会继续执行。如果这时关闭窗口，镜仓会提示等待任务完成。

按 `F11` 或点击右上角的全屏按钮可以切换全屏。关闭窗口后再次启动，镜仓会恢复上次的全屏、最大化或普通窗口状态，并记住普通窗口的宽度和高度。

## 本地镜像

启动后默认显示“本地 Docker”。镜仓通过本机 Unix 套接字或 Windows 命名管道连接 Docker，不接受指向 SSH 或 TCP 的远程 Docker 上下文。启动 Docker 服务或切换上下文后，点击“刷新”。

### 搜索与选择

输入 `redis arm64` 可以同时筛选包含 `redis` 和 `arm64` 的镜像。搜索范围包括名称、标签、镜像 ID 和平台架构，多个关键词用空格分隔。点击可排序的列名切换排序。

| 操作 | 快捷键 |
| --- | --- |
| 跳到搜索框 | `Ctrl+K` 或 `Ctrl+F` |
| 清空搜索 | `Esc` |
| 查找分组 | `Ctrl+G`，按回车选中第一项 |
| 刷新列表 | `Ctrl+R` |
| 导入镜像归档 | `Ctrl+O` |
| 全选筛选结果 | `Ctrl+A`，焦点需在搜索框外 |

macOS 上可用 `Command` 代替 `Ctrl`。表头复选框会选中所有符合当前筛选条件的镜像，包括其他页。更改搜索或筛选条件会清空选择。行尾的操作按钮只作用于当前行。

同一镜像的多个标签会分别列出，顶部的数量和总大小按完整镜像 ID 去重。共享层可能重复计入，因此总大小可能高于实际磁盘占用。点击镜像 ID 旁的按钮可复制完整 ID。

### 分组与平台架构

搜索框下方的分组可以和搜索词、“旧版标签”等筛选条件一起使用。组名旁的数字是当前条件下匹配的行数。点击“全部”可取消分组限制。刷新时会保留仍然存在的分组。

| 分组方式 | 规则 |
| --- | --- |
| 智能分组 | 优先按项目归类，例如 `seres-two/quality-statistics-job` 归入 `seres-two`。常见的 Docker Hub 官方镜像按用途归到数据库、缓存等类别，其余按共同前缀或名称归组 |
| 名称前缀 | 取同一项目内镜像名中第一个短横线、点或下划线前的部分。例如 `seres-two/quality-job` 和 `seres-two/quality-api` 归入 `seres-two/quality…` |
| 仓库地址 | 按主机名和端口分组，省略仓库地址时归到 `docker.io` |
| 镜像名称 | 合并同一完整镜像名称下的不同标签 |
| 平台架构 | 多平台镜像会出现在对应的每个分组里，在“全部”中每个镜像引用只出现一次 |

“平台 / 架构”列显示操作系统、CPU 架构和可选变体，例如 `linux/amd64`、`linux/arm64`、`linux/arm/v7`。镜仓只查询本机 Docker，Windows 通过 Docker CLI 转发请求。读取不到多平台清单时，使用 [docker image inspect](https://docs.docker.com/reference/cli/docker/image/inspect/) 返回的默认平台，仍无法确定时显示“未知”。

分组只影响列表显示，不更改镜像标签。按平台筛选后，本地导出和删除仍作用于完整镜像引用。

### 旧版标签

点击顶部“旧版标签”，可以筛出同一完整仓库名下创建时间早于最新镜像的标签。将鼠标悬停在“旧版”标记上可查看较新的标签和时间，删除确认窗口也会显示对比。

镜仓按[镜像创建时间](https://github.com/opencontainers/image-spec/blob/main/config.md#properties)比较，精确到秒，以本地时区显示。所有标签一起比较，包括 `latest`、开发分支和不同变体。标签的命名规则、本地拉取时间和打标签时间都不参与判断。同一秒内并列最新的标签都不会标为“旧版”，悬空镜像、无标签镜像、时间未知或为零的镜像不参与比较。

多个标签指向同一镜像时，创建时间相同。[可复现构建](https://docs.docker.com/build/ci/github-actions/reproducible-builds/)也可能使用固定时间戳。删除前请核对实际用途，镜仓不会自动删除标为“旧版”的镜像。

### 导出与导入

勾选镜像后点击“导出”，每项通过 [docker image save](https://docs.docker.com/reference/cli/docker/image/save/) 保存成一个独立的 TAR 文件。文件名只取镜像名称的最后一段，例如 `seres-two/quality-statistics-job:2.0.12` 导出为 `quality-statistics-job.tar`。无仓库名时采用镜像 ID 的前 12 位。归档中的标签保持不变。

在“设置”中可以更改默认导出目录和“文件重名时”的处理方式。初始目录为当前用户的主目录。导出时临时改选其他目录不会修改默认设置，缺少的目录会在导出时创建。

| 重名方式 | 保存结果 |
| --- | --- |
| 覆盖原文件（默认） | 预览中标注“将覆盖”。新归档写完后才替换旧文件，请预留足够空间 |
| 自动编号 | 保留原文件，依次保存为 `nginx (1).tar`、`nginx (2).tar` |

同一批次内重名的文件会自动编号，目标是目录或符号链接时也会编号。导出的归档可用 `docker image load -i quality-statistics-job.tar` 恢复。

点击“导入”可从默认导出目录选择一个或多个归档。普通 TAR 中有可读的 `manifest.json` 时，镜仓会预览标签，标出本机已有或同批重复的标签。gzip、bzip2、xz 和 zstd 压缩的归档由 Docker 在导入时识别。请只导入可信文件，同名标签可能改为指向后导入的镜像。

确认后，镜仓逐个执行 [docker image load](https://docs.docker.com/reference/cli/docker/image/load/)，显示每个文件的结果并刷新列表。成功导入后会清空筛选条件。导入不会启动容器。

### 删除与清理

“删除”只处理选中的项目。确认后逐项执行 `docker image rm`，有标签时按标签删除，无标签时按 ID 或摘要引用处理。遇到占用等冲突时会列出失败项，不强制删除。

**“清理悬空镜像”作用于整个本机 Docker 服务，不受当前搜索、分组和勾选范围限制。** 确认后执行 [docker image prune -f](https://docs.docker.com/reference/cli/docker/image/prune/)，由 Docker 决定可清理的镜像并报告释放的空间。没有悬空镜像时该按钮禁用。

## 远程仓库

在左上角打开“仓库管理”，点击“添加仓库”。填写连接名称和地址，可先测试连接，再保存并打开。通过左上角下拉框切换本机和多个远程仓库。“移除连接”仅移除本机连接和保存的凭据。

| 类型 | 填写方式 |
| --- | --- |
| Registry V2 | 填写主机及可选端口，例如 `https://registry.example.com:5443`。默认读取仓库目录。目录受限时可指定一个或多个完整路径，例如 `team/api, team/web` |
| Harbor | 填写 Harbor 地址和项目名。使用 Harbor API v2.0 读取项目下的镜像及标签推送时间。传输使用 Registry V2 |
| Docker Hub | 选择 Docker Hub 类型，填写 `library/nginx` 或 `myteam/app` 等路径。公开仓库可匿名访问。需要登录时填写用户名和个人访问令牌 |

### 登录与权限

- 仓库地址默认使用 HTTPS，每个仓库可以独立设置证书验证方式。HTTP 仅限匿名测试使用。登录支持用户名加密码或令牌，支持 Basic 和同源 Bearer 认证，Docker Hub 另支持官方认证域名。自定义跨域登录、网页登录和云厂商专用鉴权暂未适配。
- 默认仅本次会话使用密码或令牌。勾选“使用系统凭据存储记住密码”后，Windows 使用凭据管理器，macOS 使用钥匙串，Linux 使用 Secret Service（需要 `gir1.2-secret-1`）。
- 新连接默认只读。上传 TAR、从本机推送和作为复制目标都需要勾选“允许写入”，并具备仓库授予的读取和推送权限。填写项目后，写入范围限定在该项目内。程序不提供远程删除或垃圾回收。

### 搜索与本地对比

- 镜像详情每批读取最多 36 个标签。点击“加载更多”继续，或用“查找远程标签”匹配镜像路径或标签。上方搜索框、分组、旧版标记和统计仅针对已加载项。标签顺序来自仓库，第一批不保证包含全部新标签。部分标签读取失败时可点击“查看异常”。
- 创建时间来自镜像配置或清单中的创建时间注解。多平台镜像取各平台中最晚的已知时间，平台时间不全时显示未知。推送时间单独显示，取决于仓库接口。创建时间未知的标签不参与旧版比较。镜像层大小是各平台层及配置大小的合计。
- 本地状态根据相同镜像引用的清单摘要、配置摘要和本地平台计算。本机 Docker 不可用时显示“无法对比”。点击状态查看完整摘要和支持的平台，旁边按钮可复制清单摘要。摘要信息不足时使用“待核对”。

### 镜像传输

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

## 设置与数据位置

镜仓将导出目录、重名方式和默认平台保存在 `settings.json` 中，窗口状态单独保存在 `window.json` 中。仓库连接和所选公开证书保存在 `registries.json` 中，其中不含密码或令牌。

| 系统 | 配置目录 |
| --- | --- |
| Windows | `%APPDATA%\dockshelf` |
| macOS | `~/Library/Application Support/dockshelf` |
| Linux | `$XDG_CONFIG_HOME/dockshelf`，默认是 `~/.config/dockshelf` |

## 从源码运行与构建

Linux 桌面安装 Python 3.9+、`python3-gi`、`gir1.2-gtk-3.0`、`gir1.2-webkit2-4.1` 和 `xdg-utils` 后，在项目根目录执行 `python3 main.py`。制作通用 DEB 还需要 `dpkg` 和 `desktop-file-utils`，执行 `python3 packaging/build_linux.py` 即可。

Windows 和 macOS 使用与目标架构一致的 Python 3.12。Windows 需要 WebView2，x64 版使用系统的 .NET Framework。Windows ARM64 通过 Git 安装构建依赖，从源码启动还需安装 ARM64 版 .NET 10 桌面运行时。这两项仅供开发使用，安装成品时无需另装。

激活 Python 虚拟环境后，在项目根目录运行以下命令。

```bash
python -m pip install -r packaging/requirements-build.txt
python main.py
```

制作自带 Python 的安装包，请在目标系统使用 Python 3.12 执行 `python3 packaging/build.py`，Windows 使用 `python -X utf8 packaging/build.py`。构建脚本自动识别平台，在临时环境中安装依赖并运行测试。Linux 下已有构建依赖时，也可以运行 `python3 packaging/build_linux.py --native` 生成两种 DEB 和当前架构的压缩包。

推送 `main` 后，GitHub Actions 分别构建 Windows、macOS 和 Linux 的 AMD64、ARM64 安装包，按[应用版本](dockshelf/__init__.py)发布到 Releases。同一版本只更新成功构建的平台。各平台工具要求、单独补发安装包及校验方法见 [GitHub Actions 构建与发布说明](docs/GITHUB.md)。

## 测试

在项目根目录运行 `python3 -m unittest discover -s tests -t .`，Windows 将 `python3` 换成 `python`。只检查单实例逻辑时可运行 `python3 -m unittest tests.test_instance`。

- `python3 -m tests.window_smoke` 在 Linux 桌面使用临时配置，多次关闭并重新打开测试窗口，检查尺寸、最大化、全屏及退出全屏后的状态。
- `python3 -m tests.cli_isolated` 使用真实 Docker CLI 和临时 Unix 套接字上的模拟服务，验证多平台清单、架构回退、批量删除、清理和镜像导入。
- `python3 -m tests.gui_smoke /tmp/dockshelf-ui --fixture` 在 Linux 桌面启动隔离的模拟数据窗口，检查架构显示和排序、分组和旧版筛选、搜索、选择、导入、导出、删除和清理。需要截图时可设置 `GDK_BACKEND=x11`。
- `python3 -m tests.real_export` 从本机 Docker 读取第一项带标签镜像，导出两份到临时目录并检查归档。需要相应临时磁盘空间，不会删除或修改 Docker 镜像。
- 安装 Ubuntu 的 `docker-registry` 或将环境变量 `REGISTRY_BIN` 指向可执行文件，用 `python3 -m tests.registry_live` 验证临时仓库间的数据传输。安装 OpenSSL 后，使用 `python3 -m tests.gui_smoke /tmp/dockshelf-remote --fixture --registry` 运行远程界面和自签证书测试。测试仓库仅监听本机，使用合成镜像，本机 Docker 使用模拟数据。
