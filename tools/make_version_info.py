"""Write build/version_info.txt (Windows file version resource for PyInstaller) from common.VERSION."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import common  # noqa: E402

v = tuple(int(x) for x in common.VERSION.split(".")) + (0,)
text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Recaster contributors'),
      StringStruct('FileDescription', 'Recaster - hold Shift over a file to convert it'),
      StringStruct('FileVersion', '{common.VERSION}'),
      StringStruct('InternalName', 'Recaster'),
      StringStruct('LegalCopyright', '{common.COPYRIGHT} (MIT)'),
      StringStruct('OriginalFilename', 'Recaster.exe'),
      StringStruct('ProductName', 'Recaster'),
      StringStruct('ProductVersion', '{common.VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
with open(os.path.join(ROOT, "build", "version_info.txt"), "w", encoding="utf-8") as f:
    f.write(text)
print("wrote build/version_info.txt", common.VERSION)
