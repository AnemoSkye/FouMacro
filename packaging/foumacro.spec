# Makes FouMacro.exe:  pyinstaller packaging/foumacro.spec   (on Windows, with requirements*.txt and pyinstaller installed)
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
                                                 VSVersionInfo)

ROOT = Path(SPECPATH).parent
VERSION = re.search(r'__version__ = "(.+?)"', (ROOT / "foumacro/__init__.py").read_text()).group(1)
quad = tuple([*map(int, VERSION.split(".")), 0, 0, 0][:4])
info = VSVersionInfo(ffi=FixedFileInfo(filevers=quad, prodvers=quad), kids=[
    StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in {
        "FileDescription": "FouMacro", "ProductName": "FouMacro", "FileVersion": VERSION, "ProductVersion": VERSION,
        "OriginalFilename": "FouMacro.exe", "InternalName": "FouMacro", "LegalCopyright": "Founel and contributors, GPL-3.0. See NOTICE"}.items()])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])])

a = Analysis(
    [str(ROOT / "packaging/start.py")], pathex=[str(ROOT)],
    datas=[(str(ROOT / "foumacro/data"), "foumacro/data"), (str(ROOT / "calibration_samples"), "calibration_samples"),
           *collect_data_files("rapidocr_onnxruntime")],
    hiddenimports=["rapidocr_onnxruntime", "onnxruntime", "mss.windows"],
    excludes=["tkinter", "sympy", "mpmath", "matplotlib", "scipy", "pandas", "IPython", "pytest", "setuptools", "pip", "unittest.mock",
              "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtOpenGL"])
# Big parts that are never used: video for OpenCV, a software 3D driver, Qt's translations and spare plugins
SPARE = re.compile(r"opencv_videoio_ffmpeg|opengl32sw|d3dcompiler|Qt6(Network|Qml|Quick|OpenGL|Pdf|VirtualKeyboard)|PySide6[\\/]translations"
                   r"|^libopenblas|^msvcp140-|PIL[\\/]_avif|plugins[\\/](tls|networkinformation|generic|platforminputcontexts)", re.I)
a.binaries = [b for b in a.binaries if not SPARE.search(b[0])]
a.datas = [d for d in a.datas if not SPARE.search(d[0])]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="FouMacro", console=False, icon=str(ROOT / "packaging/foumacro.ico"),
          version=info, upx=False)
COLLECT(exe, a.binaries, a.datas, name="FouMacro", upx=False)
