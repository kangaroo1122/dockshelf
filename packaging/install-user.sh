#!/bin/sh
set -eu
cd "$(dirname "$0")"
prefix="$HOME/.local"
app="$prefix/opt/dockshelf"
link="$prefix/bin/dockshelf"
desktop="$prefix/share/applications/io.dockshelf.Dockshelf.desktop"
icon="$prefix/share/icons/hicolor/scalable/apps/io.dockshelf.Dockshelf.svg"

if [ -L "$app" ] || { [ -e "$app" ] && [ ! -f "$app/.installed-by-dockshelf" ]; }; then
    echo "安装目录已由其他程序使用，已停止操作。$app" >&2
    exit 1
fi
if { [ -e "$link" ] || [ -L "$link" ]; } && [ "$(readlink "$link" || true)" != "$app/dockshelf" ]; then
    echo "命令路径已被占用。$link" >&2
    exit 1
fi
if [ "${1:-}" = "--uninstall" ]; then
    test -f "$app/.installed-by-dockshelf"
    rm -f "$link" "$desktop" "$icon"
    rm -rf "$app"
    echo "已卸载镜仓，设置和导出的镜像文件均已保留。"
    exit 0
fi
test -x dockshelf/dockshelf
test -f io.dockshelf.Dockshelf.desktop
if [ ! -d "$app" ] && { [ -e "$desktop" ] || [ -e "$icon" ]; }; then
    echo "发现已有的同名桌面文件，已停止安装。" >&2
    exit 1
fi
mkdir -p "$prefix/opt" "$prefix/bin" "$(dirname "$desktop")" "$(dirname "$icon")"
stage=$(mktemp -d "$prefix/opt/.dockshelf.XXXXXX")
trap 'rm -rf "$stage"' EXIT
cp -R dockshelf "$stage/new"
touch "$stage/new/.installed-by-dockshelf"
cp install-user.sh "$stage/new/install-user.sh"
if [ -d "$app" ]; then mv "$app" "$stage/previous"; fi
if ! mv "$stage/new" "$app"; then
    if [ -d "$stage/previous" ]; then mv "$stage/previous" "$app"; fi
    exit 1
fi
ln -sfn "$app/dockshelf" "$link"
install -m 644 logo.svg "$icon"
while IFS= read -r line; do
    if [ "$line" = "Exec=dockshelf" ]; then
        printf 'Exec="%s"\n' "$link"
    else
        printf '%s\n' "$line"
    fi
done < io.dockshelf.Dockshelf.desktop > "$desktop"
echo "已安装镜仓。可以从应用菜单启动，或执行 $link"
