"""Run Garden tests without inheriting production deployment configuration."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
INHERITED = {
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
    "LANG", "LC_ALL", "GARDEN_TEST_CHROME", "PLAYWRIGHT_BROWSERS_PATH",
}


class TestArguments(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Unsupported test arguments. Use --help for the safe options.\n")


def main():
    parser = TestArguments()
    parser.add_argument("-q", action="count", default=0)
    parser.add_argument("-v", action="count", default=0)
    parser.add_argument("--tb", choices=("short", "line", "no"), default="short")
    parser.add_argument("-k")
    parser.add_argument("targets", nargs="*")
    options = parser.parse_args()
    if any(
        not (ROOT/target.split("::", 1)[0]).resolve().is_relative_to(ROOT/"tests")
        for target in options.targets
    ):
        parser.error("Only targets under tests/ are allowed.")
    selection = (["-q"]*options.q + ["-v"]*options.v + ["--tb="+options.tb] +
                 (["-k", options.k] if options.k else []) + options.targets)
    with TemporaryDirectory(prefix="garden-tests-") as folder:
        data = Path(folder)
        env = {key: value for key, value in os.environ.items() if key.upper() in INHERITED}
        if os.name == "nt":
            for variable in ("APPDATA", "LOCALAPPDATA"):
                child_home = data/variable
                child_home.mkdir()
                env[variable] = str(child_home)
        env.update(HOME=folder, USERPROFILE=folder, TMP=folder, TEMP=folder, TMPDIR=folder,
                   PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                   GARDEN_TEST_ROOT=folder, FLOWER_GARDEN_RUN_PROFILE="automated-test",
                   FLOWER_GARDEN_WORLD_DB=str(data/"world.sqlite3"),
                   FLOWER_GARDEN_DB=str(data/"solo.sqlite3"))
        return subprocess.call(
            [sys.executable, "-m", "flower_garden.credential_logging", sys.executable, "-m",
             "pytest", "-p", "no:cacheprovider", "--basetemp", str(data/"pytest"), *selection], cwd=ROOT, env=env,
        )


if __name__ == "__main__":
    raise SystemExit(main())
