from __future__ import annotations

import subprocess
import sys


def main() -> None:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "PackSync",
        "--collect-all",
        "textual",
        "--collect-all",
        "rich",
        "main.py",
    ]
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
