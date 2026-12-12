"""Four routes, one pinned STM32F407 USART2 example. No network without --fetch."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request

from labkit.boards import ARM, ROOT, build_arm, command, digest, qemu, renode, tool, versions

PIN = "99256dfe4b8630d707743d8917f326cf600c9eeb"
URL = "https://raw.githubusercontent.com/fcayci/stm32f4-bare-metal/" + PIN + "/"
FILES = {
    "LICENSE": "ab8af1ab386ef1fdd91f4e852083fc3258659929d39123f608dc91a30a351a08",
    "projects/uart/uart.c": "133d17c19353d5994ff73ed4b99118b56fa0f1fa855c49bdc187003a538d2ac9",
    "include/system_stm32f4xx.c": "27e148843bd9896bbb1e86c32e66ea65cb4a4aad92d4144c0d1ef03b58f91c72",
    "include/system_stm32f4xx.h": "4fe3a7f6c03882c480cbb536c359a2fa58058cc6a1b3665e48946616f887d1c7",
}
FRAME = b"https://furkan.space/\n\0"


def verify_sources(folder, fetch):
    folder.mkdir(exist_ok=True, parents=True)
    for path, expected in FILES.items():
        file = folder / Path(path).name
        if not file.exists() and fetch:
            with urllib.request.urlopen(URL + path, timeout=45) as response:
                data = response.read(50000)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("SHA256 mismatch: " + path)
            file.write_bytes(data)
        if not file.exists():
            raise FileNotFoundError(f"{file.name} missing. Use --fetch once or --sources DIR")
        if digest(file) != expected:
            raise ValueError("SHA256 mismatch: " + path)


def compare(folder, src):
    probe = ARM / "probe"
    v = versions()
    results = {"pin": PIN, "sha256": FILES, "tools": v, "frame_hex": FRAME.hex()}
    flags = ["-I" + str(probe), "-I" + str(src), "-DSTM32F407xx", "-Wno-empty-body"]
    for name in ["clock", "bypass"]:
        d = folder / name
        d.mkdir()
        sources = [src / "uart.c", src / "system_stm32f4xx.c" if name == "clock" else probe / "bypass.c"]
        image = build_arm(d, sources, flags)
        for board in ["qemu", "renode"]:
            payload, info = qemu(d, len(FRAME), probe=True) if board == "qemu" else renode(d)
            uart = payload[:len(FRAME)]
            info.update(first_frame=uart.hex(), matches=uart == FRAME)
            if name == "clock" and board == "qemu" and not uart and info["diagnostic"]:
                info.update(result="BLOCKED_RCC")
            elif uart != FRAME:
                raise RuntimeError(f"{board} {name} UART mismatch: {info}")
            else:
                info.update(result="FRAME_OK")
            image[board] = info
        results[name] = image

    for name, line in [("mock", 0), ("sil", 1)]:
        exe = folder / (name + ".exe")
        args = [tool("zig"), "cc", "-std=c11", "-Os", *flags, "-DHOST_MOCK", f"-DLINE_MODEL={line}",
                src / "uart.c", src / "system_stm32f4xx.c", probe / "host.c", "-o", exe]
        command(args, cwd=folder, timeout=1200)
        data, brr, waits = command([exe], cwd=folder, timeout=10).split()
        if (data, int(brr), int(waits)) != (FRAME.hex(), 365, 83950 if line else 23):
            raise RuntimeError(f"{name} mismatch")
        results[name] = {"first_frame": data, "brr": int(brr), "sr_polls": int(waits), "matches": True}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=ROOT / "out/upstream")
    parser.add_argument("--fetch", action="store_true", help="download only the four pinned files")
    parser.add_argument("--out", type=Path, default=ROOT / "out/probe.json")
    args = parser.parse_args()
    verify_sources(args.sources, args.fetch)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        results = compare(Path(tmp).resolve(), args.sources.resolve())
    data = json.dumps(results, indent=2, ensure_ascii=False)
    args.out.write_bytes((data + "\n").encode())
    print(data)


if __name__ == "__main__":
    main()
