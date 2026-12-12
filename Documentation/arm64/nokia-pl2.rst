Nokia 6.1 (PL2) bring-up
=======================

This branch targets the SDM630 Nokia 6.1 and uses the Nokia SDM660 4.19
kernel from LineageOS. The DVT device tree targets the FT8716 display and
touchscreen. The other board variants still use headless diagnostics.

Build
-----

Use an Android Clang toolchain, and install the host OpenSSL development
libraries with ENGINE support, pkg-config, flex, bison, bc and lz4.
The initial build uses Android Clang r536225. With that toolchain's
``bin`` directory first in PATH, run from the kernel source root::

  out="$PWD/out-pl2"
  mkdir -p "$out"
  export ARCH=arm64 LLVM=1 LLVM_IAS=1
  scripts/kconfig/merge_config.sh -m -O "$out" \
    arch/arm64/configs/vendor/sdm660-perf_defconfig \
    arch/arm64/configs/vendor/nokia/nokia.config \
    arch/arm64/configs/vendor/nokia/PL2.config
  make O="$out" olddefconfig
  make O="$out" -j"$(nproc)" Image.gz-dtb

The kernel payload is ``out-pl2/arch/arm64/boot/Image.gz-dtb``. The
appended DTBs correspond to the four SDM630 variants in the 22.2 PL2
boot image. These are the expected selector values in hexadecimal::

  DTB suffix        qcom,msm-id  qcom,board-id  fih,hw-id
  evt15             13e 0        8 0           3 1 2
  preevt            13e 0        8 0           3 0 0
  evt15-cd          13e 0        8 0           3 1 3
  dvt               13e 0        8 0           3 2 0

Both PMIC matches are preserved for each variant. The target exposes the
eMMC controller at ``soc/c0c4000.sdhci`` and limits DWC3 to high-speed USB.
The FIH memory windows are reserved at their stock addresses. Ramoops uses
the 2 MiB pstore window for a 1 MiB console buffer and four 256 KiB crash
records. Readback after a reboot still needs to be checked on hardware.

The PL2 configuration uses the ramdisk even when the bootloader passes
``skip_initramfs``. This supplies Android init with
``androidboot.force_normal_boot=1`` for a normal boot while preserving
the recovery path when the bootloader omits the flag.

For LineageOS 24.0 integration, the investigated PL2 and SDM660 common
trees are at c9726f03e45f and 8918c603ddab respectively. The kernel
payload needs a compatible ramdisk and must be tested on PL2 hardware
before using it as a replacement boot image.

Initial DVT boot tests
----------------------

On the SDM630 DVT handset (FIH ID ``3 2 0``), the bootloader accepted
both temporary boot images. USB disconnected during the handoff and
ADB did not appear in the observation window. The first image used all
four DTBs with the stock 22.2 ramdisk. The second used only the DVT DTB
with ramoops enabled and fit the kernel-to-ramdisk spacing in the stock
boot header. This second result means reducing the payload size alone
did not restore USB enumeration.

The unmodified official 22.2 boot image reached Android with
``4.4.302-perf+`` through the same fastboot command. Allow more than
30 seconds for this control. The installed custom 4.4 kernel reserves
the pstore address but has no ramoops backend attached, so its empty
pstore directory does not indicate whether 4.19 wrote any records.

A DVT-only 4.19 test with a minimal initramfs also accepted the
fastboot transfer. The initramfs was designed to request a reboot to
the bootloader from PID 1, but the host did not see fastboot return
automatically. The result does not distinguish a failure before
userspace from a failure in the 4.19 restart path.

The repacked 4.4 DVT-only control with the same initramfs and original
load addresses returned to fastboot without user input. This confirms
the single-DTB packaging and the probe work with the stock kernel.
A matching 4.4 ramoops reader boot image was built using the stock
kernel and ramdisk. The reader uses the 4.19 memory address and size,
console and record sizes, and ECC disabled. It has yet to be tested
after a failed 4.19 handoff.

TAS reference and PL2 community control
---------------------------------------

The Nokia X71 PVT recovery bring-up used the community
`nokia-msm8998/android_kernel_nokia_sdm660_419` tree at
``10365ae9e3163``. Its diagnostics identified Venus, camera and GPU
initcalls and used a warm reset to read ramoops. The same initcall
blacklist on this PL2 kernel did not make the userspace reboot probe
return to fastboot. The matching 4.4 ramoops reader booted, registered
the backend and found no retained records.

The ``tools/boot/pl2-stage-probe.py`` helper constructs single-DVT
temporary images from an ARM64 ``Image``, its ``System.map``, a DVT
DTB, a diagnostic ramdisk and a known-good version 0 boot header.
``do_basic_setup`` uses a PSCI reset and was followed by a prompt
return to the installed 4.4 system. The reset reason was ambiguous.
The later ``run_init_process`` probe requested a reboot to fastboot
and the device instead returned to the installed system.

The community repository also has a PL2-specific branch at
``21247235cba7``. It branches before the current LineageOS kernel and
has its own DVT device tree and framebuffer early console. A build
with the official 22.2 ramdisk produced live output on the PL2
screen. The log repeatedly reported IPA RX DMA mapping failures and
SWIOTLB exhaustion. The 22.2 header passes ``swiotlb=1``, which sets
the 4.19 pool to one allocation segment instead of the default pool.
This parameter is absent from the LineageOS 24.0 board configuration.

Removing only ``swiotlb=1`` let the same community kernel and official
22.2 ramdisk advance into the installed 22.2 Android userspace. The
screen showed servicemanager, Keymaster and a SurfaceFlinger RenderEngine
tombstone with ``output buffer not gpu writeable``. The later screen
captures show the Android service failure loop instead of the IPA RX
allocation errors. ADB still did not enumerate. The photos establish
userspace execution on the community kernel but do not establish a
complete Android boot or recovery startup.

``tools/boot/pl2-hardware-probe.sh`` can be packaged as ``/init`` with
a static ARM BusyBox at ``/bin/busybox``. It reports PID 1, eMMC
size, reads the first sector of each boot slot into ``/dev/null``,
and reports USB gadget controller state to ``/dev/kmsg``.
Use the community DVT DTB's framebuffer early console to read the
results when ADB is unavailable.

Community 4.19 recovery milestone
---------------------------------

The community DVT kernel at ``21247235cba7`` booted Lineage Recovery
on the PL2 over ``fastboot boot``. This test used the official
22.2 recovery ramdisk, a single DVT DTB and the stock version 0
boot header. Remove ``swiotlb=1`` from the header command line.
In the community tree, disable
``CONFIG_PROC_CMDLINE_APPEND_ANDROID_FORCE_NORMAL_BOOT`` while
keeping ``CONFIG_INITRAMFS_IGNORE_SKIP_FLAG=y``. Move the local
``proc_command_line_tail`` declaration into the corresponding
conditional block in ``fs/proc/cmdline.c`` to build with that
option disabled.

For ADB, ``tools/boot/pl2-recovery-ramdisk.py`` replaces the stock
``/adb_keys`` symlink with one supplied host public key and selects
the ``a800000.dwc3`` gadget controller at boot. This preparation is
local to the temporary boot image.

The verified recovery shell reported ``4.19.325-cip131-st15-perf``
with SELinux enforcing, FIH hardware ID ``3 2 0`` and the UDC in
``configured`` state. The HS400 Enhanced Strobe eMMC exposed both
boot slots, which matched the SHA-256 of the 4.4 backups. With
slot ``_b`` active, ``system_b`` and ``vendor_b`` were mounted using
``ro,noload``, read for Android 15 version metadata and unmounted.
The temporary recovery did not write the boot slots.

The community PL2 branch carries a debug change that maps
``reboot bootloader`` to recovery. Use the hardware bootloader key
combination to leave this temporary recovery for another fastboot
test. This test verifies recovery on the community kernel. The
official LineageOS 24.0 kernel branch still needs the equivalent
board bring-up and validation.

On a second temporary boot, ADB again reported the community 4.19
version, SELinux enforcing, a configured UDC and matching boot
slot hashes. Removing ``androidboot.quiescent=1`` from the boot header
enabled the visible recovery UI. The display and physical keys work
on the handset. Touch does not work with this build.

The working 4.4 kernel registered the FocalTech driver at I2C
``4-0038`` on this handset. In community 4.19 the device tree creates
the same client, but ``CONFIG_TOUCHSCREEN_FTS`` is disabled and the
driver's default chip and compatible string differ from PL2.
``tools/boot/pl2-community-ft8716.patch`` targets community commit
``21247235cba7``. It includes the recovery config change above and
enables the matching FT8716 settings without automatic firmware
upgrades. The test image built successfully. Touch registration
was confirmed on two temporary boots. The I2C client bound
to ``fts_ts``, and recovery exposed it as a third input device
alongside ``qpnp_pon`` and ``gpio-keys``. The user confirmed touch
and physical key operation in the recovery menu. The second boot
also passed ADB, SELinux enforcing and both boot-slot hash checks.
The touch build reused the authenticated recovery ramdisk and
the interactive test command line.

DVT recovery on the LineageOS kernel
------------------------------------

The DVT tree imports the FT8716 panel, touch, keypad, microSD and battery
data from the community PL2 tree at ``21247235cba7``. It retains the PL2
eMMC, high-speed USB, vendor fstab and ramoops configuration. The display
uses MDSS framebuffer. The PL2 FocalTech configuration uses the FT8716
chip IDs and disables automatic firmware upgrades. The R69338 panel and
Goodix touchscreen remain to be validated on hardware with those parts.

The PL2 fragment keeps normal Android boot as the default when the
bootloader passes ``skip_initramfs``. To test recovery over
``fastboot boot``, disable the cmdline translation in the test build
after merging the config fragments::

  scripts/config --file "$out/.config" -d PROC_CMDLINE_APPEND_ANDROID_FORCE_NORMAL_BOOT
  make O="$out" olddefconfig
  make O="$out" -j"$(nproc)" Image.gz-dtb
  cat "$out/arch/arm64/boot/Image.gz" \
    "$out/arch/arm64/boot/dts/vendor/qcom/sdm630-pl2-dvt.dtb" \
    > "$out/Image.gz-dtb-pl2-dvt-recovery"

Package the single-DTB payload with the compatible recovery ramdisk and
version 0 boot header. Remove ``swiotlb=1`` and
``androidboot.quiescent=1`` when repacking the official 22.2 header for
this interactive recovery test. Verify the payload fits below the ramdisk
load address before booting. The previous community test entries describe
the on-device control for this test.

The DVT changes in ``32fac4425526`` booted into the LineageOS 22.2
recovery ramdisk over fastboot. The device identified the FT8716 panel
through MDSS and bound the touchscreen at I2C ``4-0038`` to ``fts_ts``.
The recovery menu responded to touch and physical keys. ADB worked with
SELinux enforcing, and the kernel registered the ramoops backend.
Both boot-slot SHA-256 hashes matched the pre-test backups. The active
``system_b`` and ``vendor_b`` partitions mounted with ``ro,noload`` and
reported Android 15. The kernel logged a GIC interrupt-translation
warning during platform discovery, and recovery continued.

With the existing version 0 header the kernel load address is
``0x00008000`` and the ramdisk load address is ``0x01000000``.
The verified single-DVT payload was 16,677,425 bytes, leaving
67,023 bytes before the ramdisk. The build with all four DTBs was
17,537,656 bytes and exceeds that gap. Use the single DVT for
the next temporary recovery test. Packaging all four variants and
booting a matching LineageOS 24.0 ramdisk still need validation.

LineageOS 24.0 recovery build
-----------------------------

``tools/boot/pl2-4.19.xml`` pins the PL2, Nokia SDM660 common, Samsung
NFC and vendor projects, and the kernel validated above. Copy it to
``.repo/local_manifests/`` in a LineageOS 24.0 checkout and sync its six
project paths. The reference build used Android 17.0.0_r1, release
configuration ``cp2a`` and the ``userdebug`` variant.

On the reference build server, a symlink named ``out-pl2`` in the
checkout points to its output directory on an SSD. Set ``OUT_DIR`` to
the relative symlink name. The tested Soong version rejects absolute
output paths during module analysis. Use the physical source directory
when the checkout itself is accessed through a symlink.

The reference ``vendor/lineage`` revision (``ccd5973``) uses a sandbox
rule that omits the scripts and bionic tools used by 4.19 and only copies
declared output files. Apply ``tools/boot/pl2-lineage-vendor-kbuild.patch``
to that project. It lets the kernel header generator keep the full
exported include tree, tracks Kbuild inputs and passes absolute output
paths to Kbuild when the Android output directory is relative.

Run from the Android source root in Bash::

  cd -P .
  export OUT_DIR=out-pl2
  export SOONG_NINJA=ninja SOONG_INCREMENTAL_ANALYSIS=false
  source build/envsetup.sh
  breakfast PL2 userdebug
  m -j20 bootimage

The PL2 product uses recovery-as-boot. The build output is
``out-pl2/target/product/PL2/boot.img``. The reference build completed
with the four DTBs and a legacy LZ4 recovery ramdisk. Its 17,516,724-byte
kernel payload exceeded the gap encoded in the version 0 header by
772,276 bytes.
The successful incremental build took 11 minutes 47 seconds and used
about 24 GiB of SSD output space.

For the initial 24.0 recovery test, pair the verified single-DVT
recovery kernel with the 24.0 ramdisk and boot header. Use
``tools/boot/pl2-recovery-ramdisk.py`` with the host's ADB public key and
``lz4`` installed. The repacked kernel and DTB leave 67,023 bytes before
the ramdisk load address. Keep the authenticated image local to the
test host.

The single-DVT test booted over fastboot and reported
``24.0-20261212-UNOFFICIAL-PL2``, Android 17 (API 37) and
kernel ``4.19.325-cip136-st20-perf``. The recovery menu displayed
normally and responded to touch and physical keys. ADB reported
SELinux enforcing, an active USB gadget, the FT8716 panel and an
``fts_ts`` binding at I2C ``4-0038``. Both boot-slot hashes matched
the backups. The active Android 15 system and vendor partitions
could be read using ``ro,noload``. The GIC interrupt-translation
warning was still present in this first image.

A second temporary boot used all four DTBs, the same recovery kernel
and ramdisk, and the original version 0 header. The kernel payload
was 17,539,379 bytes. The DVT device selected hardware ID ``3 2 0``
and recovered ADB, display and FT8716 registration. The bootloader's
live DT reported ``linux,initrd-start = 0x84429000`` on both boots,
above the actual kernel address range. The nominal gap check is
conservative for the tested PL2 fastboot path. Installed boot and
the other PL2 hardware variants still need verification.

The live DVT device tree had no trigger type for the WCD9xxx
audio interrupt. The codec driver requests a high-level interrupt.
A temporary DVT image setting the type to ``IRQ_TYPE_LEVEL_HIGH``
removed the GIC warning and retained display, touch registration
and ADB. A follow-up temporary boot with all four rebuilt DTBs
selected DVT, applied the level-high setting and retained the same
recovery behavior. Both boot-slot hashes still matched the backups.
Audio playback still needs testing under Android.

Full system migration
---------------------

The existing PL2 LineageOS 22.2 installation uses standalone ext4
system and vendor partitions on both slots. The 24.0 device tree
uses retrofit dynamic partitions. It places metadata for the logical
partitions on the physical system partition of each slot. Build the
regular ROM with ``m bacon`` and the first-install retrofit package
with ``m otardppackage``. The stock PL2 vendor configuration also adds
firmware partitions to OTA payloads. For a first-boot test on the
existing firmware, apply ``tools/boot/pl2-lineage-ota-system-only.patch``
to ``device/nokia/PL2`` before building the retrofit package.
Inspect the generated payload to confirm that it is a full retrofit
update with only ``boot``, ``system`` and ``vendor`` operations.
The ABL, XBL, modem, Keymaster, TZ and DSP image bytes already
match the 24.0 vendor images on both slots of the test handset.

Apply ``tools/boot/pl2-retrofit-ota.patch`` to the reference
``build/make`` revision (``90d006387398``). Full OTA target files can
omit block maps. The retrofit packager must also expand sparse
``OTA/super_*.img`` images before passing them to the payload generator,
which writes physical block-device bytes.

The first 24.0 test package, SHA-256
``a55fd1c3f9b79216b1c841b72ef7d23a57f5d2d74e1abec7dcd541588b04f7e3``,
installed to slot A and booted recovery. Android rebooted to fastboot.
The installed ``system_a`` and ``vendor_a`` matched the payload hashes
but retained Android sparse headers. As a result, first-stage mount
could not read the logical partition table from ``system_a``.

Before sideloading, verify the ZIP, SDK 37, the retrofit flag and a
full A/B payload containing only ``boot``, ``system`` and ``vendor``,
with no postinstall operations or OTA wipe flag. Extract the two
physical images from the signed ZIP and check their raw sizes and
logical partition table. With the Android host tools on ``PATH``::

  unzip -p "$ota" payload.bin > "$work/payload.bin"
  ota_extractor --payload="$work/payload.bin" \
    --partitions=system,vendor --output_dir="$work"
  test "$(stat -c %s "$work/system.img")" = 3221225472
  test "$(stat -c %s "$work/vendor.img")" = 1073741824
  lpdump --all "$work/system.img"

The metadata must describe the ``system`` and ``vendor`` block
devices and the ``odm``, ``product``, ``system``, ``system_ext``
and ``vendor`` logical partitions.

The corrected OTA, SHA-256
``cdbd568a3310f89ef51a2834fcf087961aa91173966645a55a0e70aa9c1095df``,
passed these checks. ``lpunpack`` also recovered all five filesystems
from the two physical images, including the ``system_ext`` extents
split across them.

Before an A-slot test, the running slot was confirmed as B.
The original boot images and byte-for-byte backups of ``system_a``,
``vendor_a`` and ``logdump`` were checked against device hashes.
The 24.0 fstab uses the shared ``logdump`` partition for ``/metadata``
and both slots use the same userdata partition. The installed 22.2
fstab uses ``fileencryption=ice``, while 24.0 uses v2 file encryption
with inline encryption. Slot B preserves the boot and system volumes.
Back up user data separately before attempting the first Android boot.

The 24.0 device tree already sets ``ro.bpf.kver_override=5.10.239``
for the upstream LineageOS BPF loader. The PL2 4.19 kernel contains the
BPF backports and shares the BPF core tree, arm64 JIT, network filter
implementation and UAPI with the official SM8250 4.19 reference.
Recovery also verified BPF ring buffer and device hash map creation,
socket storage with BTF, and successful loading of an unattached
cgroup SKB program on the device.

The corrected OTA was sideloaded to slot A on the DVT handset after
formatting ``/data`` and ``/metadata`` in recovery. Slot A recovery read
the installed dynamic partition table. The written payload ranges
matched the three signed partition hashes, and full SHA-256 sums of
the three slot B partitions matched the pre-installation backups.

Android on slot A completed setup and a subsequent normal reboot.
ADB reported ``sys.boot_completed=1``, Android 17 (API 37),
``4.19.325-cip136-st20-perf-g507bea78c63d``, SELinux enforcing and
file-based encryption. Touch and physical buttons worked in Android.
SurfaceFlinger, vold, netd and the audio and camera service processes
started. Enabling Wi-Fi failed because the vendor HAL could not open
``/dev/wlan``. The shipped kernel config had ``CONFIG_QCA_CLD_WLAN``
disabled, and ``wlan0`` did not appear.

Hardware tests after first boot
-------------------------------

On the released DVT image, the touchscreen was unresponsive on the
first screen and recovered after a display power cycle. FocalTech probed
successfully and the logs recorded its recovery on the later unblank.
The user also reported that Bluetooth could scan, but attempting to
pair reset the phone. Android later recorded a separate panic with
the modem crashing during subsystem restart. The pairing attempt
itself did not leave a readable panic trace.

Android enumerated zero cameras and the ALSA timer was the only sound
device. The shipped tree disabled CCI and selected the Tavil reference
sound card. Restore the DVT camera wiring and the internal codec
configuration from the PL2 4.4 tree. Media compatibility tests showed
the HAL progressing past its missing ``msm_config`` node once the
legacy group was supplied. The HAL then rejected the 4.19 subdevice
types. The legacy ioctl now also returns the 4.4 subdevice type.

The modem repeatedly failed and restarted on the release kernel.
A temporary boot confirmed that it could share the stock 8 MiB FIH NV
region with the modem. Both the combined hardware test and the test
using the original DVT peripherals with only the NV phandle added
reset before Android reported boot completion. The handset returned
to the installed kernel and the desktop.

A follow-up temporary boot used the DVT camera, audio and touch
changes with the NV assignment disabled. The FT8716 logged successful
initialization on the first unblank. The PL2 internal sound card
registered as ``card0``, and the audio HAL loaded its calibration
files. The camera HAL opened the sensor initialization subdevice,
then reported zero available cameras. The modem failed to provide a
reason through SMEM item 421. After the reset, the installed Android
reported a modem subsystem restart panic and reached the desktop.
Playback, recording, camera capture, touch input before the first
screen power cycle and Bluetooth pairing still need functional
validation.
