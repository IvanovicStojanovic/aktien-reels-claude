"""Run the same forecaster from a command line or a Python notebook."""

from pathlib import Path
import runpy
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
# Installed packages contain assets. The source checkout keeps one canonical copy.
ASSETS = ROOT / "assets"
if not ASSETS.is_dir() and ROOT.parent.name == "skills" and ROOT.name == "virality-forecaster":
    ASSETS = ROOT.parent.parent / "examples"


def run(*args):
    """Call the installed CLI in a notebook with no shell or child process."""
    if args == ("demo",):
        return demo()
    # Do not let a notebook's arguments or modules from another skill affect this run.
    saved_path, saved_args = sys.path, sys.argv
    names = ("creator_model", "forecast_models", "recent")
    saved = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    try:
        sys.path = [str(SCRIPTS), *saved_path]
        script = str(SCRIPTS / "vforecast.py")
        sys.argv = [script, *map(str, args)]
        runpy.run_path(script, run_name="__main__")
    finally:
        sys.path, sys.argv = saved_path, saved_args
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def demo():
    """Run the coffee example without reading or updating any account folder."""
    history = ASSETS / "creator_history.csv"
    judge = ASSETS / "judge_sample.json"
    if not history.is_file() or not judge.is_file():
        raise SystemExit("Missing coffee example. Use the complete skill folder or download.")
    print("DEMO  Fictional coffee account | TikTok | 7 days | 10,000-view goal")
    with tempfile.TemporaryDirectory() as work:
        run("profile", "--data", work, "--platform", "tiktok", "--history", history)
        run("forecast", "--data", work, "--judge", judge, "--goal", "10K", "--no-log")


if __name__ == "__main__":
    run(*sys.argv[1:])
