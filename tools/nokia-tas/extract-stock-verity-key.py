#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Append the stock boot image's dm-verity public certificate to a PEM bundle."""

import argparse
import gzip
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


def get_certificate(kernel, key_id):
    # Stock X.509 certificates fit in a DER sequence with a two-byte length.
    for match in re.finditer(re.escape(key_id), kernel):
        lower = max(0, match.start() - 8192)
        for seq in re.finditer(b"\x30\x82", kernel[lower:match.start()]):
            offset = lower + seq.start()
            end = offset + 4 + int.from_bytes(kernel[offset + 2:offset + 4], "big")
            if end > len(kernel) or end < match.end() or end - offset > 8192:
                continue
            cert = kernel[offset:end]
            parsed = subprocess.run(
                ["openssl", "x509", "-inform", "DER", "-noout", "-ext", "subjectKeyIdentifier"],
                input=cert, capture_output=True,
            )
            if parsed.returncode == 0 and key_id.hex() in re.sub(
                rb"[^a-fA-F0-9]", b"", parsed.stdout
            ).decode().lower():
                return subprocess.check_output(
                    ["openssl", "x509", "-inform", "DER", "-outform", "PEM"], input=cert
                )
    raise SystemExit("Could not find the stock verity public certificate")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot_image", type=Path)
    parser.add_argument("bundle", type=Path, help="new PEM file named verity.x509.pem")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        work = Path(directory)
        subprocess.run(
            ["magiskboot", "unpack", "-n", "-h", str(args.boot_image.resolve(strict=True))],
            cwd=work, check=True,
        )
        header = (work / "header").read_text()
        match = re.search(r"(?<!\S)veritykeyid=id:([0-9a-fA-F]{40})(?!\S)", header)
        if not match:
            raise SystemExit("Expected a stock veritykeyid=id:<40 hex digits> argument")
        stock = gzip.decompress((work / "kernel").read_bytes())
    key_id = bytes.fromhex(match.group(1))
    cert = get_certificate(stock, key_id)
    defaults = Path(__file__).resolve().parents[2] / "certs" / "verity.x509.pem"
    with args.bundle.open("xb") as bundle:
        bundle.write(defaults.read_bytes().rstrip() + b"\n" + cert)
    print("Added stock public certificate " + key_id.hex())


if __name__ == "__main__":
    main()
