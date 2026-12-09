#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare a PL2 recovery ramdisk for ADB with a specified host public key."""

import argparse
import gzip
from pathlib import Path


INIT_RC = b"system/etc/init/hw/init.rc"
ADB_KEYS = b"adb_keys"
ADB_INIT = (
    b"\non boot\n"
    b"    setprop sys.usb.controller a800000.dwc3\n"
    b"    setprop sys.usb.config adb\n"
)


def align(offset):
    return (offset + 3) & ~3


def patch_archive(source, public_key):
    output = bytearray()
    offset = 0
    seen = set()
    while offset + 110 <= len(source):
        header = bytearray(source[offset:offset + 110])
        if header[:6] != b"070701":
            raise ValueError("expected a newc cpio entry")
        name_size = int(header[94:102], 16)
        data_size = int(header[54:62], 16)
        name_end = offset + 110 + name_size
        data_start = align(name_end)
        entry_end = align(data_start + data_size)
        if not name_size or entry_end > len(source) or source[name_end - 1]:
            raise ValueError("truncated cpio entry")
        name = source[offset + 110:name_end - 1]
        data = source[data_start:data_start + data_size]

        if name == b"TRAILER!!!":
            if seen != {ADB_KEYS, INIT_RC}:
                raise ValueError("expected both adb_keys and the recovery init script")
            return bytes(output + source[offset:])
        if name in {ADB_KEYS, INIT_RC}:
            if name in seen:
                raise ValueError(f"duplicate archive entry: {name!r}")
            seen.add(name)
            if name == ADB_KEYS:
                # The stock archive points at a key on the unmounted product partition.
                header[14:22] = f"{0o100644:08x}".encode()
                data = public_key
            else:
                data += ADB_INIT
            header[54:62] = f"{len(data):08x}".encode()
            output.extend(header)
            output.extend(name + b"\x00")
            output.extend(bytes(align(len(output)) - len(output)))
            output.extend(data)
            output.extend(bytes(align(len(output)) - len(output)))
        else:
            output.extend(source[offset:entry_end])
        offset = entry_end
    raise ValueError("missing cpio trailer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ramdisk", type=Path, help="original gzip ramdisk")
    parser.add_argument("public_key", type=Path, help="authorized host adbkey.pub")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    key = args.public_key.read_bytes().strip()
    if not key or len(key.splitlines()) != 1:
        parser.error("provide a single ADB public key")
    source = gzip.decompress(args.ramdisk.read_bytes())
    ramdisk = patch_archive(source, key + b"\n")
    args.output.write_bytes(gzip.compress(ramdisk, compresslevel=9, mtime=0))


if __name__ == "__main__":
    main()
