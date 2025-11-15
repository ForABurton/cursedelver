#!/usr/bin/env python3
"""
cursedelveronefiler.py
Build a single .pyz archive that includes all cursedelver* and notals* modules recursively,
with optional compression, embedded build metadata, and a self-contained CLI.
"""

import os
import sys
import zipfile
import tempfile
import shutil
from pathlib import Path
from datetime import datetime

OUTPUT_PYZ = "cursedelver.pyz"
BUILD_VERSION = "1.2"
BUILD_TIMESTAMP = datetime.utcnow().isoformat() + "Z"


# ------------------------------------------------------------
# Source collection
# ------------------------------------------------------------
def collect_sources():
    """Find all relevant .py files and directories to include."""
    base_dir = Path(".").resolve()
    sources, include_dirs = [], []

    prefixes = ("cursedelver", "notals", "curses")

    # Collect top-level Python files
    for py_file in base_dir.glob("*.py"):
        if py_file.name.startswith(prefixes):
            sources.append(py_file)

    # Collect relevant directories recursively
    for p in base_dir.iterdir():
        if p.is_dir() and p.name.startswith(prefixes):
            include_dirs.append(p.name)

    return sources, include_dirs


def copy_recursive(src_dir, dst_dir):
    """Recursively copy .py files preserving directory structure."""
    for root, dirs, files in os.walk(src_dir):
        for d in dirs:
            (Path(dst_dir) / Path(root).relative_to(src_dir) / d).mkdir(parents=True, exist_ok=True)
        for f in files:
            if f.endswith(".py"):
                full_src = Path(root) / f
                arc_rel = Path(root).relative_to(src_dir) / f
                dst_file = Path(dst_dir) / arc_rel
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(full_src, dst_file)


# ------------------------------------------------------------
# Build logic
# ------------------------------------------------------------
def build_pyz(output=OUTPUT_PYZ):
    """Build the compressed pyz archive with metadata."""
    sources, include_dirs = collect_sources()
    tempdir = Path(tempfile.mkdtemp())

    try:
        # Copy core Python files
        for src in sources:
            shutil.copy(src, tempdir / src.name)

        # ----------------------------------------------------
        # Add stub so "import cursedelver" resolves correctly
        # ----------------------------------------------------
        (tempdir / "cursedelver.py").write_text(
            "from cursedelvermeta import *\n"
        )

        # Copy directories recursively
        for d in include_dirs:
            copy_recursive(Path(d), tempdir / d)

        # Write main entrypoint
        main_py = tempdir / "__main__.py"
        main_py.write_text(MAIN_PYZ_ENTRYPOINT)

        pyz_path = Path(output).absolute()
        with zipfile.ZipFile(pyz_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(tempdir):
                for f in files:
                    full = Path(root) / f
                    arcname = full.relative_to(tempdir)
                    info = zipfile.ZipInfo(arcname.as_posix())
                    info.date_time = (2020, 1, 1, 0, 0, 0)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with open(full, "rb") as fh:
                        zf.writestr(info, fh.read())

            # Embed build metadata
            meta = f"BUILD_VERSION={BUILD_VERSION}\nBUILD_TIMESTAMP={BUILD_TIMESTAMP}\n"
            info = zipfile.ZipInfo("__build_info__.txt")
            info.date_time = (2020, 1, 1, 0, 0, 0)
            zf.writestr(info, meta.encode("utf-8"))

        os.chmod(pyz_path, os.stat(pyz_path).st_mode | 0o111)
        print(f"✅ Built {pyz_path} with compression and metadata")

    finally:
        # Interactive cleanup confirmation
        try:
            answer = input(f"Delete temporary build directory {tempdir}? [y/N]: ").strip().lower()
        except EOFError:
            # Non-interactive environment -> do **not** delete
            answer = "n"

        if answer == "y":
            shutil.rmtree(tempdir)
            print("Temporary directory removed.")
        else:
            print(f"Temporary directory left intact at: {tempdir}")



# ------------------------------------------------------------
# Enhanced __main__.py for the PYZ runtime
# ------------------------------------------------------------
MAIN_PYZ_ENTRYPOINT = """#!/usr/bin/env python3
\"\"\"Entry point for the cursedelver.pyz archive.\"\"\"
import sys, os, json, traceback, importlib.util, io, zipfile

# Try to import Delver runtime
try:
    import cursedelvermeta as delver
except ImportError:
    try:
        import cursedelver as delver
    except ImportError as e:
        print("Cannot import Delver runtime:", e)
        sys.exit(1)

# Try to import notals (optional)
try:
    import notals
    HAVE_NOTALS = True
except ImportError:
    HAVE_NOTALS = False


def usage():
    print("Usage:")
    print("  cursedelver.pyz [options] <file_or_directory>")
    print("Options:")
    print("  --advertise        Print Delver capabilities as JSON")
    print("  --delve <file>     Force Delver to inspect a file")
    print("  --version, -V      Print build metadata and exit")
    if HAVE_NOTALS:
        print("  <directory>        Explore directory with notals")
    sys.exit(1)

def load_embedded_pyz_notals():
    here = os.path.dirname(sys.argv[0])
    candidate = os.path.join(here, "notals.pyz")
    if os.path.isfile(candidate) and candidate not in sys.path:
        sys.path.insert(0, candidate)
# Load notals if present in this archive or as sibling `.pyz`
load_embedded_pyz_notals()
try:
    import notals
    HAVE_NOTALS = True
except ImportError:
    HAVE_NOTALS = False


def print_version():
    try:
        # Locate and read embedded metadata
        with zipfile.ZipFile(sys.argv[0], 'r') as zf:
            info = zf.read('__build_info__.txt').decode('utf-8', 'ignore')
        print("cursedelver.pyz build info:")
        print(info.strip())
    except Exception as e:
        print("Cannot read build info:", e)
    sys.exit(0)


def run_delve(target):
    try:
        delver.delve(target)
    except Exception:
        traceback.print_exc()
        sys.exit(1)


def main():
    if len(sys.argv) < 2:
        usage()

    arg = sys.argv[1]

    if arg in ('--version', '-V'):
        print_version()

    if arg == '--advertise':
        try:
            print(json.dumps(delver.advertiseDelveableFileExtensions(as_json=True), indent=2))
        except Exception:
            traceback.print_exc()
            sys.exit(1)
        return

    if arg == '--delve' and len(sys.argv) > 2:
        return run_delve(sys.argv[2])

    if os.path.isfile(arg):
        return run_delve(arg)
    elif os.path.isdir(arg):
        if not HAVE_NOTALS:
            print("notals not bundled; cannot inspect directory")
            sys.exit(1)
        return notals.run(arg)
    else:
        usage()


if __name__ == "__main__":
    main()
"""

# ------------------------------------------------------------
# Build trigger
# ------------------------------------------------------------
if __name__ == "__main__":
    build_pyz()


