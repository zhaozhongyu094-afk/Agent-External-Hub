"""Simulation-only ARM builds and finite, headless UART captures."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
ARM = ROOT / "arm"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"{name} missing from PATH. See 安装与后端.md.")
    return str(Path(path).resolve())


def command(args, cwd=ROOT, timeout=120):
    p = subprocess.run(args, cwd=cwd, input=b"", capture_output=True, timeout=timeout)
    text = (p.stdout + p.stderr).decode("utf-8", "replace")
    if p.returncode:
        raise RuntimeError(f"{Path(args[0]).name} returned {p.returncode}: {text[-1600:]}")
    return text


def versions():
    return {name: command([tool(name), arg]).splitlines()[0] for name, arg in (
        ("zig", "version"), ("renode", "--version"), ("qemu-system-arm", "--version"))}


def build_arm(folder: Path, sources, extra=()):
    elf = folder / "image.elf"
    args = [tool("zig"), "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4",
            "-std=c11", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-stack-protector",
            "-Os", "-Wl,--gc-sections", "-Wl,-T," + str(ARM / "stm32f4.ld"),
            ARM / "start.c", *extra, *sources, "-o", elf]
    warnings = command(args, cwd=folder)
    if warnings.strip():
        raise RuntimeError(warnings)
    data = elf.read_bytes()
    if data[:5] != b"\x7fELF\x01" or struct.unpack_from("<H", data, 18)[0] != 40:
        raise RuntimeError("not an ARM ELF32 image")
    entry, phoff = struct.unpack_from("<II", data, 24)
    size, count = struct.unpack_from("<HH", data, 42)
    for i in range(count):
        kind, offset, addr = struct.unpack_from("<III", data, phoff + i * size)
        if kind == 1 and addr == 0x08000000:
            stack, reset = struct.unpack_from("<II", data, offset)
            if stack == 0x20020000 and entry == reset and entry & 1:
                return {"elf_sha256": digest(elf), "reset": hex(reset), "sp": hex(stack)}
    raise RuntimeError("unexpected stack, Thumb entry or vector base")


def qemu(folder: Path, min_bytes: int, probe=False):
    """The example loops forever. Stop only this child after a bounded observation."""
    uart = folder / "qemu.uart"
    trace = folder / "qemu.log"
    args = [tool("qemu-system-arm"), "-machine", "netduinoplus2", "-display", "none",
            "-serial", "null", "-serial", "file:qemu.uart", "-monitor", "none",
            "-kernel", "image.elf"]
    if probe:
        args += ["-d", "in_asm,unimp,guest_errors", "-D", "qemu.log"]
    deadline = time.monotonic() + 30
    with subprocess.Popen(args, cwd=folder, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as p:
        try:
            while time.monotonic() < deadline:
                if p.poll() is not None:
                    raise RuntimeError("QEMU exited early: " + p.stderr.read().decode(errors="replace"))
                if uart.exists() and uart.stat().st_size >= min_bytes:
                    break
                if probe and trace.exists() and b"RCC peripheral only supports" in trace.read_bytes():
                    # Allow any later writes to arrive before classifying the wait.
                    time.sleep(0.50)
                    break
                time.sleep(0.02)
            else:
                raise RuntimeError("QEMU UART capture timed out")
        finally:
            if p.poll() is None:
                p.terminate()
            p.communicate(timeout=10)
    log = trace.read_text(errors="replace") if probe else ""
    evidence = [s.strip() for s in log.splitlines() if "RCC peripheral only" in s]
    pc = re.findall(r"^0x[0-9a-fA-F]+:", log, re.M)
    return uart.read_bytes()[:min_bytes], {"diagnostic": evidence[:1], "last_blocks": pc[-3:]}


def renode(folder: Path, seconds: str = "0.001"):
    """Use the installed device models without the optional online SVD tag file."""
    binary = Path(tool("renode"))
    cpus = Path(os.environ.get("RENODE_CPUS", binary.parent / "platforms/cpus"))
    model = (cpus / "stm32f4.repl").read_text(encoding="utf-8")
    offline = "\n".join(line for line in model.splitlines() if "ApplySVD" not in line)
    if "http://" in offline or "https://" in offline:
        raise RuntimeError("unexpected URL in the installed platform")
    (folder / "offline.repl").write_text(offline + "\n", encoding="utf-8")
    # Renode's auto-generated "$CWD/..." include does not escape spaces.
    base = folder.resolve().as_posix()
    if any(c in base for c in "\n\r\t;`$\"#"):
        raise ValueError("use an ordinary path for the Renode work directory")
    escaped = base.replace(" ", "\\ ")
    script = f"""mach create
machine LoadPlatformDescription @offline.repl
sysbus LoadELF @image.elf
sysbus.cpu VectorTableOffset 0x08000000
sysbus.usart2 CreateFileBackend "{base}/renode.uart" true
emulation RunFor "{seconds}"
sysbus.cpu PC
sysbus ReadDoubleWord 0x40023800
sysbus ReadDoubleWord 0x40023808
quit
"""
    (folder / "run.resc").write_text(script, encoding="utf-8")
    output = command([binary, "--config", str(folder / "local.config"), "--disable-gui",
                      "--plain", "--console", "-e", f"i @{escaped}/run.resc"], cwd=folder, timeout=180)
    uart = folder / "renode.uart"
    if not uart.exists() or "Downloading" in output or "[ERROR]" in output:
        raise RuntimeError(output[-1500:])
    warnings = [s.split("[WARNING] ", 1)[1].strip() for s in output.splitlines()
                if "[WARNING] " in s]
    values = re.findall(r"^0x[\da-fA-F]+", output, re.M)
    return uart.read_bytes(), {"warnings": warnings[:4], "pc_cr_cfgr": values[-3:]}
