from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from tests.make_sample import create_sample

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
DIST = PROJECT / "dist" / "PDFLens"


def copy_third_party_licenses() -> None:
    destination = DIST / "licenses"
    destination.mkdir(parents=True, exist_ok=True)
    site_packages = Path(sys.executable).parent.parent / "Lib" / "site-packages"
    prefixes = (
        "pypdfium2",
        "pypdf",
        "PySide6",
        "shiboken6",
        "PyInstaller",
        "img2pdf",
        "Pillow",
        "pikepdf",
        "lxml",
    )
    for metadata in site_packages.glob("*.dist-info"):
        if not metadata.name.lower().startswith(tuple(prefix.lower() for prefix in prefixes)):
            continue
        for license_dir_name in ("licenses", "LICENSES"):
            license_dir = metadata / license_dir_name
            if license_dir.is_dir():
                target = destination / metadata.name
                shutil.copytree(license_dir, target, dirs_exist_ok=True)
        for pattern in ("LICENSE*", "COPYING*", "NOTICE*"):
            for license_file in metadata.glob(pattern):
                if license_file.is_file():
                    target_dir = destination / metadata.name
                    target_dir.mkdir(exist_ok=True)
                    shutil.copy2(license_file, target_dir / license_file.name)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.exists():
        shutil.copy2(python_license, destination / "Python-LICENSE.txt")


def main() -> None:
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", str(ROOT / "PDFLens.spec")],
        cwd=PROJECT,
        check=True,
    )
    copy_third_party_licenses()
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.txt", DIST / "THIRD_PARTY_NOTICES.txt")
    create_sample(DIST / "interoperability-demo.pdf")
    print(DIST / "PDFLens.exe")


if __name__ == "__main__":
    main()
