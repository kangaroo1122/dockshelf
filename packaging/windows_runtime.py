"""Bundle Microsoft's ARM64 desktop runtime beside the frozen Windows app."""
import hashlib
import shutil
import tempfile
import urllib.request
import zipfile

# SHA-512 values published in Microsoft's .NET 10 release metadata.
# https://builds.dotnet.microsoft.com/dotnet/release-metadata/10.0/releases.json
VERSION = "10.0.16"
ARCHIVES = {
    "Runtime/dotnet-runtime": (
        "e72917884cf40bc236d201797916dda0d0f40a1f753163affaecd9b022f115f2"
        "7bf37fa1e2d44a294370ff27c4233c1c8ef669c5ccf1ef781ef5b498cbf04caf"
    ),
    "WindowsDesktop/windowsdesktop-runtime": (
        "c0981b394dc9390499932ec693f663fa0862455f6d0c0ef4674e1d2343a5ba09"
        "10cd51a69cceb49777b30aad31ff841b79f25e8cf51643cc100ad6ad12dad67e"
    ),
}


def bundle_runtime(app):
    # WindowsDesktop ZIP contains WinForms, but not the host or core runtime.
    dest = app / "dotnet"
    dest.mkdir()
    for archive, checksum in ARCHIVES.items():
        family, name = archive.split("/")
        url = f"https://builds.dotnet.microsoft.com/dotnet/{family}/{VERSION}/{name}-{VERSION}-win-arm64.zip"
        print("Downloading", url, flush=True)
        with tempfile.TemporaryFile() as tmp:
            with urllib.request.urlopen(url, timeout=120) as response:
                shutil.copyfileobj(response, tmp)
            tmp.seek(0)
            if hashlib.file_digest(tmp, "sha512").hexdigest() != checksum:
                raise RuntimeError(f"SHA-512 mismatch for {name}")
            tmp.seek(0)
            with zipfile.ZipFile(tmp) as package:
                package.extractall(dest)
    for path in [f"host/fxr/{VERSION}/hostfxr.dll", f"shared/Microsoft.NETCore.App/{VERSION}/coreclr.dll",
                 f"shared/Microsoft.WindowsDesktop.App/{VERSION}/System.Windows.Forms.dll",
                 f"shared/Microsoft.WindowsDesktop.App/{VERSION}/Microsoft.Win32.SystemEvents.dll"]:
        if not (dest / path).is_file():
            raise RuntimeError(f"Missing runtime file: {path}")
