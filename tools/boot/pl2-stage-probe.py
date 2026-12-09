#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build a diagnostic PL2 boot image that resets at a kernel stage."""

import argparse
import gzip
from pathlib import Path
import shlex
import struct
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="kernel output directory")
    parser.add_argument("boot", type=Path, help="known-good PL2 v0 boot image")
    parser.add_argument("dtb", type=Path, help="PL2 DVT device tree")
    parser.add_argument("ramdisk", type=Path, help="diagnostic ramdisk")
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", required=True, choices=(
        "start_kernel", "do_basic_setup", "run_init_process",
    ))
    parser.add_argument("--cmdline", help="replace the boot image command line")
    args = parser.parse_args()

    symbols = {}
    for line in (args.build / "System.map").read_text().splitlines():
        address, _, name = line.split(maxsplit=2)
        symbols[name] = int(address, 16)

    raw = bytearray((args.build / "arch/arm64/boot/Image").read_bytes())
    entry_branch, = struct.unpack_from("<I", raw)
    if (raw[56:60] != b"ARMd" or entry_branch >> 26 != 5 or
            (entry_branch & 0x03ffffff) * 4 != symbols["stext"] - symbols["_text"]):
        parser.error("Image and System.map do not match the expected ARM64 entry")

    address = symbols[args.stage]
    if args.stage == "run_init_process":
        # adr x0, bootloader; b kernel_restart
        displacement = symbols["kernel_restart"] - address - 4
        if displacement % 4 or not -(1 << 27) <= displacement < (1 << 27):
            parser.error("kernel_restart is out of branch range")
        branch = 0x14000000 | ((displacement // 4) & 0x03ffffff)
        probe = struct.pack("<II", 0x10000040, branch) + b"bootloader\0"
    else:
        # PSCI SYSTEM_RESET via SMC, followed by a wait loop.
        probe = struct.pack("<8I", 0xd2800120, 0xf2b08000, 0xaa1f03e1,
                            0xaa1f03e2, 0xaa1f03e3, 0xd4000003,
                            0xd503205f, 0x17ffffff)

    offset = address - symbols["_text"]
    next_address = min(value for value in symbols.values() if value > address)
    if (offset < 64 or offset % 4 or offset + len(probe) > len(raw) or
            address + len(probe) > next_address):
        parser.error("the probe does not fit at the selected symbol")
    raw[offset:offset + len(probe)] = probe
    dtb = args.dtb.read_bytes()
    if dtb[:4] != b"\xd0\x0d\xfe\xed":
        parser.error("expected a flattened device tree")
    hardware_id = subprocess.check_output(
        ["fdtget", "-tx", str(args.dtb), "/", "fih,hw-id"], text=True,
    ).split()
    if hardware_id != ["3", "2", "0"]:
        parser.error("expected the PL2 DVT hardware ID")

    payload = gzip.compress(raw, compresslevel=9, mtime=0) + dtb
    with tempfile.TemporaryDirectory(prefix="pl2-stage-probe-") as temp:
        work = Path(temp)
        kernel = work / "Image.gz-dtb"
        kernel.write_bytes(payload)
        cmd = shlex.split(subprocess.check_output([
            "unpack_bootimg", "--boot_img", str(args.boot), "--out",
            str(work), "--format=mkbootimg",
        ], text=True))
        # unpack_bootimg writes a separate file called 'kernel'.
        if cmd[cmd.index("--header_version") + 1] != "0":
            parser.error("expected a PL2 boot image with header version 0")
        cmd[cmd.index("--kernel") + 1] = str(kernel)
        cmd[cmd.index("--ramdisk") + 1] = str(args.ramdisk)
        if args.cmdline is not None:
            if len(args.cmdline.encode()) >= 512:
                parser.error("diagnostic command line must fit the primary v0 field")
            cmd[cmd.index("--cmdline") + 1] = args.cmdline
        with args.boot.open("rb") as source:
            _, kernel_addr, _, ramdisk_addr = struct.unpack_from("<4I", source.read(24), 8)
        if kernel_addr + len(payload) > ramdisk_addr:
            parser.error("kernel payload overlaps the nominal ramdisk load address")
        subprocess.run(["mkbootimg", *cmd, "-o", str(args.output)], check=True)


if __name__ == "__main__":
    main()
