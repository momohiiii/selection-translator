"""Build and inspect an isolated Windows x64 release."""

import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent
NAME = "SelectionTranslator"
VERSION = "0.1.0"
PYTHON_VERSION = (ROOT / ".python-version").read_text(encoding="ascii").strip()
PYTHON_TAG = "".join(PYTHON_VERSION.split(".")[:2])
PYTHON_ZIP = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_SHA256 = "352e232f25b5120508f11a6dfc1bd9076d3e70c30977d552a63338838c2ae8fb"
SOURCES = (
    "translator.pyw", "windows_desktop.py", "ui_automation.py",
    "deepseek_service.py", "login_startup.py", "popup.py",
)
DOCUMENTS = ("README.md", "LICENSE", "THIRD-PARTY-NOTICES.md", "docs/popup-preview.jpg")
TK_BINARIES = ("_tkinter.pyd", "tcl90.dll", "tcl9tk90.dll", "libtommath.dll", "zlib1.dll")
LAUNCHER = "启动划词即译.cmd"
ROOT_FILES = (LAUNCHER, *DOCUMENTS, "THIRD-PARTY-PYTHON-TK.txt")
LAUNCH_COMMAND = (
    '@echo off\r\n'
    'setlocal\r\n'
    'if not exist "%~dp0runtime\\pythonw.exe" (\r\n'
    '    echo Extract the entire ZIP before launching the app.\r\n'
    '    pause\r\n'
    '    exit /b 1\r\n'
    ')\r\n'
    'start "" "%~dp0runtime\\pythonw.exe" -B "%~dp0app\\translator.pyw"\r\n'
)
SECRET = re.compile(rb"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{24,}")
PRIVATE_NAMES = {"settings.json", "settings.tmp", "credentials.json", ".git"}
SMOKE_PROGRAM = """
import runpy
from pathlib import Path
import sys

entry = runpy.run_path(sys.argv[1])
tk = entry["tk"]
root = tk.Tk()
root.withdraw()
try:
    entry["configure_styles"](root)
    if entry["read_preferences"]()["key"] or entry["environment_key"]():
        raise RuntimeError("A clean release profile has a prefilled API key.")
    expected = Path(sys.argv[2]).resolve()
    if not Path(sys.executable).resolve().is_relative_to(expected):
        raise RuntimeError("The release used a Python installation outside the bundle.")
finally:
    root.destroy()
"""


def check_release_file(relative, data):
    if any(name.lower() in PRIVATE_NAMES or name.lower() == ".env" or name.lower().startswith(".env.")
           for name in relative.parts):
        raise ValueError(f"Private file in release: {relative}")
    if SECRET.search(data):
        raise ValueError(f"Possible API credential in release: {relative}")


def write_release(bundle, destination):
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for file in sorted(bundle.rglob("*")):
            if file.is_file():
                if file.is_symlink() or not file.resolve().is_relative_to(bundle.resolve()):
                    raise ValueError(f"Unexpected link in release: {file.name}")
                relative = PurePosixPath(NAME) / file.relative_to(bundle)
                data = file.read_bytes()
                check_release_file(relative, data)
                archive.writestr(str(relative), data)


def check_archive(path):
    app = PurePosixPath(NAME, "app")
    runtime = PurePosixPath(NAME, "runtime")
    allowed_files = {PurePosixPath(NAME, name) for name in ROOT_FILES}
    allowed_files.update(app / name for name in SOURCES)
    required_runtime = ("python.exe", "pythonw.exe", f"python{PYTHON_TAG}.zip",
                        f"python{PYTHON_TAG}._pth", *TK_BINARIES)
    with ZipFile(path) as archive:
        names = set()
        for item in archive.infolist():
            relative = PurePosixPath(item.filename)
            if (not relative.parts or relative.parts[0] != NAME or ".." in relative.parts
                    or any("\\" in part or ":" in part for part in relative.parts)
                    or item.filename.casefold() in names):
                raise ValueError(f"Unexpected path in release: {relative}")
            names.add(item.filename.casefold())
            if not item.is_dir():
                check_release_file(relative, archive.read(item))
                if relative not in allowed_files and runtime not in relative.parents:
                    raise ValueError(f"Unexpected file in release: {relative}")
        for required in sorted(allowed_files | {runtime / name for name in required_runtime}):
            if str(required).casefold() not in names:
                raise ValueError(f"Missing release file: {required}")


def smoke_archive(path):
    check_archive(path)
    with tempfile.TemporaryDirectory(prefix="划词即译 发布验收-") as scratch:
        directory = Path(scratch)
        profile = directory / "profile"
        profile.mkdir()
        with ZipFile(path) as archive:
            archive.extractall(directory)
        extracted = directory / NAME
        runtime = extracted / "runtime"
        entry = extracted / "app" / "translator.pyw"
        environment = {name: os.environ[name] for name in ("SystemRoot", "WINDIR", "TEMP", "TMP")
                       if name in os.environ}
        environment["LOCALAPPDATA"] = str(profile)
        try:
            result = subprocess.run(
                [str(runtime / "python.exe"), "-B", "-c", SMOKE_PROGRAM, str(entry), str(runtime)],
                cwd=directory, env=environment, capture_output=True, encoding="utf-8", errors="replace",
                timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError("The portable interpreter did not start. Check its Windows runtime files.") from error
        if result.returncode:
            detail = result.stderr.strip().splitlines()
            raise ValueError("The extracted bundle could not initialize the app. Check the packaged Tk and "
                             f"Python dependencies. {detail[-1] if detail else ''}")


def stage_runtime(runtime, archive):
    if archive is None:
        with urlopen(PYTHON_ZIP, timeout=45) as response:
            data = response.read()
    else:
        data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != PYTHON_SHA256:
        raise ValueError("The CPython download did not match the published SHA256.")
    with ZipFile(io.BytesIO(data)) as python:
        python.extractall(runtime)
    (runtime / f"python{PYTHON_TAG}._pth").write_text(f"python{PYTHON_TAG}.zip\n.\n../app\n", encoding="ascii")

    installed = Path(sys.base_prefix)
    for name in TK_BINARIES:
        shutil.copyfile(installed / "DLLs" / name, runtime / name)
    tkinter = runtime / "tkinter"
    tkinter.mkdir()
    for source in (installed / "Lib" / "tkinter").glob("*.py"):
        shutil.copyfile(source, tkinter / source.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-zip", type=Path, help="Reuse an official CPython ZIP instead of downloading it.")
    arguments = parser.parse_args()
    if sysconfig.get_platform() != "win-amd64" or tuple(map(int, PYTHON_VERSION.split("."))) != sys.version_info[:3]:
        raise SystemExit(f"Build with official Python {PYTHON_VERSION} x64 for Windows and its Tk component.")
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    final = output / f"{NAME}-v{VERSION}-windows-x64.zip"
    with tempfile.TemporaryDirectory(prefix="selection-translator-release-") as folder:
        bundle = Path(folder) / NAME
        app = bundle / "app"
        app.mkdir(parents=True)
        for name in SOURCES:
            data = (ROOT / name).read_bytes()
            check_release_file(PurePosixPath(name), data)
            (app / name).write_bytes(data)
        for name in DOCUMENTS:
            destination = bundle / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, destination)
        stage_runtime(bundle / "runtime", arguments.runtime_zip)
        (bundle / LAUNCHER).write_bytes(LAUNCH_COMMAND.encode("ascii"))
        shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", bundle / "THIRD-PARTY-PYTHON-TK.txt")
        with tempfile.NamedTemporaryFile(dir=output, suffix=".zip.tmp", delete=False) as archive:
            temporary = Path(archive.name)
        try:
            write_release(bundle, temporary)
            smoke_archive(temporary)
            temporary.replace(final)
        finally:
            temporary.unlink(missing_ok=True)
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    print(f"{final}\nSHA256 {digest}")


if __name__ == "__main__":
    main()
