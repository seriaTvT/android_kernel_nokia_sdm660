#!/bin/busybox sh
# SPDX-License-Identifier: GPL-2.0-only
# Temporary PL2 initramfs entry point.

export PATH=/bin
busybox mkdir -p /proc /sys /dev
busybox mount -t proc proc /proc
busybox mount -t sysfs sysfs /sys
busybox mknod /dev/kmsg c 1 11

log()
{
	printf '<3>PL2-PROBE: %s\n' "$*" >/dev/kmsg
}

log "PID=$$ kernel=$(busybox uname -r)"
for attempt in 1 2 3 4 5 6; do
	[ -e /sys/class/block/mmcblk0 ] && break
	busybox sleep 2
done

if [ -e /sys/class/block/mmcblk0 ]; then
	read -r sectors </sys/class/block/mmcblk0/size
	log "eMMC mmcblk0 sectors=$sectors"
	for partition in /sys/class/block/mmcblk0p*; do
		[ -f "$partition/uevent" ] || continue
		while IFS= read -r property; do
			case "$property" in
				PARTNAME=boot_a|PARTNAME=boot_b)
					IFS=: read -r major minor <"$partition/dev"
					node="/dev/${property#PARTNAME=}"
					if busybox mknod "$node" b "$major" "$minor" &&
					   busybox dd if="$node" of=/dev/null bs=512 count=1 2>/dev/null; then
						log "${property#PARTNAME=} can be read"
					else
						log "${property#PARTNAME=} read failed"
					fi
					;;
			esac
		done <"$partition/uevent"
	done
else
	log "eMMC not enumerated"
fi

for udc in /sys/class/udc/*; do
	[ -d "$udc" ] || continue
	read -r state <"$udc/state"
	log "UDC ${udc##*/} state=$state"
done
log "diagnostics complete"
busybox sleep 25
busybox reboot -f
while :; do busybox sleep 30; done
