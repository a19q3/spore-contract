#!/usr/bin/env python3
"""Publish a complete contract build and carry forward unrelated files."""
import ctypes
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys


def exchange(artifacts, output):
    libc = ctypes.CDLL(None, use_errno=True)
    source, destination = map(os.fsencode, (artifacts, output))
    if sys.platform.startswith("linux"):
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            # Some libcs lack the wrapper even though the kernel has the syscall.
            helper = artifacts.parent / "rename-exchange"
            source_file = Path(__file__).with_name("rename-exchange.c")
            subprocess.run(["cc", str(source_file), "-o", str(helper)], check=True)
            subprocess.run([str(helper), str(artifacts), str(output)], check=True)
            return
        at_fdcwd = -100
        result = renameat2(at_fdcwd, source, at_fdcwd, destination, 2)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(source, destination, 2)
    else:
        sys.exit("Replacing a build profile requires atomic directory exchange")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), output)


def publish(artifacts, output, optional_contracts):
    lock = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if output.is_symlink() or (output.exists() and not output.is_dir()):
            sys.exit(f"Expected a build profile directory at {output}")
        if not output.exists():
            artifacts.rename(output)
            return

        managed = {entry.name for entry in artifacts.iterdir()} | set(optional_contracts)
        for entry in output.iterdir():
            if entry.name in managed:
                continue
            staged = artifacts / entry.name
            if entry.is_symlink() or not entry.is_dir():
                shutil.copy2(entry, staged, follow_symlinks=False)
            else:
                shutil.copytree(entry, staged, symlinks=True)
        # A failed exchange leaves the previous build directory in place.
        exchange(artifacts, output)
    finally:
        os.close(lock)


if __name__ == "__main__":
    publish(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
