#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0
set -euo pipefail

if (( $# != 6 )); then
    printf 'Usage: %s Image stock-boot.img busybox check-verity gen_init_cpio output.img\n' "$0" >&2
    exit 2
fi

image=$(realpath "$1")
base=$(realpath "$2")
busybox=$(realpath "$3")
verity=$(realpath "$4")
cpio_tool=$(realpath "$5")
output=$(realpath -m "$6")
source_dir=$(dirname "$(realpath "$0")")

if [[ "$base" == "$output" || -e "$output" ]]; then
    printf 'Choose a new output file.\n' >&2
    exit 2
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"

magiskboot unpack -n -h "$base"
test -s kernel_dtb
cp "$image" Image
# Honor skip_initramfs in /proc/cmdline while loading the diagnostic ramdisk.
magiskboot hexpatch Image 736B69705F696E697472616D667300 77616E745F696E697472616D667300
gzip -n -9 < Image > kernel

cp "$busybox" arm64-busybox
cp "$verity" check-verity
cp "$source_dir/init" init
cat > initramfs.list <<'LIST'
dir /bin 0755 0 0
dir /dev 0755 0 0
dir /dev/mapper 0755 0 0
dir /proc 0755 0 0
dir /sys 0755 0 0
dir /config 0755 0 0
dir /check 0755 0 0
nod /dev/console 0600 0 0 c 5 1
nod /dev/null 0666 0 0 c 1 3
file /bin/busybox arm64-busybox 0755 0 0
file /bin/check-verity check-verity 0755 0 0
file /init init 0755 0 0
LIST
"$cpio_tool" initramfs.list | gzip -n -9 > ramdisk.cpio

python3 - <<'PY'
from pathlib import Path

header = Path("header")
lines = header.read_text().splitlines()
matches = [index for index, line in enumerate(lines) if line.startswith("cmdline=")]
if len(matches) != 1:
    raise SystemExit("Expected one boot header command line")
index = matches[0]
args = lines[index].partition("=")[2].split()
args = [arg for arg in args if not arg.startswith("initcall_blacklist=")]
args.insert(1, "initcall_blacklist=adsp_loader_init")
cmdline = " ".join(args)
if len(cmdline.encode()) >= 512:
    raise SystemExit("TAS fastboot only forwards the first 512 bytes of the boot command line")
lines[index] = "cmdline=" + cmdline
header.write_text("\n".join(lines) + "\n")
PY

magiskboot repack -n "$base" repacked.img
magiskboot verify repacked.img
mkdir verified
(
    cd verified
    magiskboot unpack -n -h ../repacked.img
    for section in header kernel kernel_dtb ramdisk.cpio; do
        cmp "$section" "../$section"
    done
)
install -m 0644 repacked.img "$output"
