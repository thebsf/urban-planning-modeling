"""Run one of the bundled Blender scripts. Pass the script as UTF-8 via stdin."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    p = argparse.ArgumentParser(description="Blender background runner for this skill only")
    p.add_argument("--blender", default=os.environ.get("BLENDER_EXE", "blender"))
    p.add_argument("job", choices=["massing", "audit"])
    p.add_argument("args", nargs=argparse.REMAINDER)
    args = p.parse_args()
    engine = shutil.which(args.blender)
    if not engine:
        p.error("Please provide --blender PATH or set BLENDER_EXE")
    src = Path(__file__).resolve().with_name(args.job + ".py")
    code = src.read_text(encoding="utf-8-sig")
    compile(code, src.name, "exec")
    expr = ("import sys;exec(compile(sys.stdin.buffer.read().decode('utf8'),"
            + repr(src.name) + ",'exec'),{'__name__':'__main__'})")
    cmd = [engine, "-b", "--factory-startup", "--disable-autoexec",
           "--python-exit-code", "1", "--python-expr", expr, "--", *args.args]
    return subprocess.run(cmd, input=code.encode("utf8"),
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode


if __name__ == "__main__":
    sys.exit(main())
