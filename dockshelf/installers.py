"""Platform and package names shared by the installer build and update checks."""
import platform
import sys


def current_target():
    system = {"win32":"windows", "darwin":"macos", "linux":"linux"}.get(sys.platform)
    cpu = platform.machine().lower()
    if sys.platform == "win32":
        import sysconfig
        # platform.machine() may report the host under x64 emulation.
        cpu = sysconfig.get_platform().removeprefix("win-").lower()
    arch = {"amd64":"amd64", "x86_64":"amd64", "aarch64":"arm64", "arm64":"arm64"}.get(cpu)
    if not system or not arch or sys.maxsize < 2**32:
        return None
    return system + "-" + arch


def products(target):
    system, arch = target.split("-")
    if system == "linux":
        return [f"dockshelf_{arch}.deb", f"dockshelf-linux-{arch}.tar.gz", "dockshelf_all.deb"]
    return [f"DockShelf-{target}." + {"windows":"exe","macos":"dmg"}[system]]
