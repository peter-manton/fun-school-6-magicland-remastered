"""Run Magicland regression checks locally."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = ROOT / "build/releases/Magicland-HD-Patcher.zip"


def run(*args, env=None):
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    package = parser.add_mutually_exclusive_group()
    package.add_argument("--build-package", action="store_true", help="Compile and check a fresh patcher ZIP")
    package.add_argument("--package", type=Path, help="Check an existing patcher ZIP")
    parser.add_argument("--disc", type=Path, help="Run both install checks using an original CUE or BIN")
    parser.add_argument("--gameplay", action="store_true", help="Drive the game on the interactive Windows desktop")
    parser.add_argument("--case", action="append", metavar="NAME",
                        help="Select a gameplay case. Repeat to select multiple cases.")
    parser.add_argument("--game", type=Path, default=ROOT / "build/Magicland-Win11",
                        help="Installation to use for gameplay")
    args = parser.parse_args()
    if args.disc and args.disc.suffix.lower() not in (".cue", ".bin"):
        parser.error("--disc needs a CUE or BIN to exercise both mixed-mode and data-only installation")
    if args.case and not args.gameplay:
        parser.error("--case requires --gameplay")

    env = os.environ.copy()
    env.pop("MAGICLAND_PACKAGE", None)
    try:
        if args.build_package or (args.disc and not args.package):
            run("scripts/package_patcher.py")
            args.package = DEFAULT_PACKAGE
        if args.package:
            env["MAGICLAND_PACKAGE"] = str(args.package.resolve())
        run("-m", "unittest", "discover", "-s", "tests", "-v", env=env)
        if args.disc:
            for mode in ((), ("--data-only",)):
                run("tests/verify_windows_install.py", str(args.package.resolve()),
                    str(args.disc.resolve()), *mode)
        if args.gameplay:
            cases = [arg for name in args.case or () for arg in ("--case", name)]
            run("tests/smoke_windows_gameplay.py", str(args.game.resolve()), *cases)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)


if __name__ == "__main__":
    main()
