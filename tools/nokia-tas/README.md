# Nokia X71 stock Android 9 boot test

This procedure was tested on a TAS PVT Nokia X71 with 00CN_1_18J firmware
in slot B. It produces a temporary diagnostic boot image with the shared
4.4.302 kernel, the stock DTB, and a small initramfs. The initramfs verifies
the system partition with the stock dm-verity key and hands PID 1 over to
Android. It skips the ADSP loader pending investigation of the reset during
ADSP startup. Audio and sensor services may time out. On the test phone,
Android completed boot at about 190 seconds.

## Build the kernel

Merge the TAS board and stock system-as-root fragments on top of the
SDM660 defconfig. Use an ARM64 Android kernel toolchain with an ARM32
compiler for the compat vDSO. The tested build used Android Clang 12 and
Android GCC 4.9 toolchains.

```sh
mkdir -p out
ARCH=arm64 scripts/kconfig/merge_config.sh -m -O out \
  arch/arm64/configs/sdm660-perf_defconfig \
  arch/arm64/configs/vendor/nokia/nokia.config \
  arch/arm64/configs/vendor/nokia/TAS.config \
  arch/arm64/configs/vendor/nokia/TAS-stock.config
```

Extract the stock firmware's public X.509 certificate and build `Image`.
Set `CROSS_COMPILE` and `CROSS_COMPILE_ARM32` to the prefixes for the
ARM64 and ARM32 GNU tools respectively, and put Android Clang 12 on
`PATH`. For the tested ROM the additional certificate is HMD Nokia_PDA
with subject key identifier `a6fbfa0d257c5e8b146933a39cf811eb723cc45c`.

```sh
mkdir -p out/tas-certs
tools/nokia-tas/extract-stock-verity-key.py /path/to/stock-boot.img   out/tas-certs/verity.x509.pem
make O=out ARCH=arm64 CC=clang LD=ld.lld CLANG_TRIPLE=aarch64-linux-gnu-   CROSS_COMPILE="$CROSS_COMPILE" CROSS_COMPILE_ARM32="$CROSS_COMPILE_ARM32"   olddefconfig
make O=out ARCH=arm64 CC=clang LD=ld.lld CLANG_TRIPLE=aarch64-linux-gnu-   CROSS_COMPILE="$CROSS_COMPILE" CROSS_COMPILE_ARM32="$CROSS_COMPILE_ARM32"   SYSTEM_TRUSTED_KEYS_SRCPREFIX="$PWD/out/tas-certs/" -j8 Image
```

The extraction tool reads the embedded public certificate and appends it to
the default bundle. dm-verity still checks the system partition on the
diagnostic boot.

## Pack and run the temporary image

Provide the built `out/arch/arm64/boot/Image`, a stock boot image for the
running firmware, a static ARM64 BusyBox, and a statically linked ARM64
build of `check-verity.c`. The helper is a standard Linux C program and can be
compiled with an AArch64 musl compiler using `-static`. Use the kernel's
compiled host tool `out/usr/gen_init_cpio` and a host `magiskboot`.

```sh
tools/nokia-tas/pack-stock-probe.sh \
  out/arch/arm64/boot/Image /path/to/stock-boot.img \
  /path/to/aarch64-busybox /path/to/check-verity \
  out/usr/gen_init_cpio tas-test.img
fastboot boot tas-test.img
adb shell 'uname -r; getprop sys.boot_completed'
```

The probe requires slot B. It reports progress in the USB product name
before releasing the USB controller to Android. A successful boot returns
`4.4.302-perf` and `1` from the two ADB commands.

## ADSP investigation

The stock DTB and firmware can boot the diagnostic 4.4.302 kernel and mount
both system and vendor through dm-verity. With ADSP enabled on the tested
phone, the secure PAS authentication/reset call returned with transport
status zero and firmware status zero. The system then reset before the
normal PIL reset-complete message.

A temporary three-second delay before dropping the SCM bandwidth vote let
ADSP report its power/clock-ready interrupt. Correcting the vote reference
count and retaining the vote for a test boot each still reproduced a reset.
The observations narrow the investigation to ADSP bring-up and leave the
specific failure unresolved. The boot probe continues to skip the ADSP
loader.

With ADSP skipped, the Android system log showed about 116.5 seconds
between the start of AudioService and the next SystemServer service.
The crash log reported an IAudioFlinger timeout. The sensor daemon also
reported SMGR timeouts. Keep these in mind when measuring boot progress.

### HMD 4.4.153 control build

On the same TAS PVT phone, HMD's [Nokiax71_V1.18K source release][hmd-x71]
built with Android GCC 4.9 and GNU binutils booted 00CN_1_18J with the ADSP
loader enabled. With the verification initramfs above and the ADSP loader
enabled, the boot animation ended at 33.1 seconds. Replacing only the kernel
in the backed-up boot image gave 25.5 seconds, with the original ramdisk, DTB,
and command line. AudioFlinger responded and SensorService reported 42
hardware sensors running in both cases. On the kernel-only boot, the kernel
log recorded `adsp: Brought out of reset` and the power/clock-ready interrupt.
The crash log was empty. The same kernel-only procedure with kernel.org
[GCC 5.5 and GNU binutils][gcc-55] also booted. ADSP became ready at 5.55
seconds and the boot animation ended at 26.5 seconds. AudioFlinger reported
hardware status zero and active mixer output threads, and all 42 hardware
sensors were running.

Copy the running firmware's kernel config into the HMD build directory.
Set `out` to an absolute output path and `CROSS_COMPILE_ARM32` to the
Android ARM32 tool prefix. Use the HMD release as the current directory
and put Android GCC 4.9 and its GNU binutils on `PATH`.

```sh
mkdir -p "$out"
adb exec-out cat /proc/config.gz | gzip -dc > "$out/.config"
make O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-android- \
  CC=aarch64-linux-android-gcc LD=aarch64-linux-android-ld olddefconfig
make O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-android- \
  CROSS_COMPILE_ARM32="$CROSS_COMPILE_ARM32" \
  CROSS_COMPILE_COMPAT="$CROSS_COMPILE_ARM32" \
  CC=aarch64-linux-android-gcc LD=aarch64-linux-android-ld \
  LDFLAGS_vmlinux='-p --no-undefined -X -pie -Bsymbolic --build-id --strip-debug' \
  -j8 Image
```

The build uses the HMD source release's trust bundle, which already
contains the Nokia_PDA public certificate. On an OpenSSL 3 host, the old
host tools may require explicit include and library paths. The test used
host Clang and pointed `HOSTLOADLIBES_extract-cert` and
`HOSTLOADLIBES_sign-file` at `libcrypto.so.3`.

To reproduce the kernel-only boot on this firmware, run the following
in an empty working directory using the backed-up `boot_b.img` for the
running firmware:

```sh
magiskboot unpack -n -h /path/to/boot_b.img
gzip -n -9 < "$out/arch/arm64/boot/Image" > kernel
magiskboot repack -n /path/to/boot_b.img hmd-test.img
magiskboot verify hmd-test.img
fastboot boot hmd-test.img
adb shell 'cat /proc/version; getprop sys.boot_completed'
adb shell 'dumpsys -t 5 media.audio_flinger; dumpsys -t 5 sensorservice'
```

The 4.4.302 shared tree, configured from that same running firmware,
still reset after handing off to Android with Clang 12/LLD, Clang 12/GNU
ld, and GCC 11/GNU ld. This config required enabling
`CONFIG_SND_SOC_SDM660_COMMON` and compiling the legacy touchscreen
tentative definitions with `-fcommon`. Android GCC 4.9 built the HMD source,
while the 4.4.302 ARM64 tree requires GCC 5.1 or later. The Clang 12/LLD
build of the HMD source reset before the root-mount checkpoint.

With the original ramdisk and command line, 4.4.302 built with GCC 5.5
or GCC 11 reset and returned to the installed kernel. The two GCC 5.5
builds used the same ARM64 compiler and linker. The HMD build using
GCC 11 also reset before ADB became available. After the failed 4.4.302
boots, the PMIC reported a hard reset followed by a cold boot. The
secure-world per-CPU reset counters were zero. The 4.4.302 USB console
showed no Linux subsystem restart request or panic before the reset,
including with subsystem restart work disabled for one diagnostic boot.

Replacing the SMP2P driver with the HMD version and fixing early-return
lock leaks in the legacy SMEM driver were each tested in a temporary
4.4.302 image. Both images reset. The SMP2P test reset before the root
checkpoint, while the SMEM test reached Android init. The source of the
reset remains undetermined.

### Historical 4.4.302 checkpoints

Two additional temporary boots used the kernel.org GCC 5.5 toolchain
and replaced only the kernel in the same backed-up boot image. Both
builds kept the ADSP loader enabled.

| Source revision | TAS PVT boot result |
| --- | --- |
| [`b171377bb8b1`][tas-import], first TAS config fragment | USB disconnected before ADB. Android later reported the installed 4.4.153 kernel and FIH reset code `0x27`. The effective kernel config matched the previously tested 4.4.302 head. |
| [`2abe836a583e`][lineage-20], older LineageOS 20 tree | USB disconnected before ADB. Android later reported the installed 4.4.153 kernel and FIH reset code `0x21`. Kconfig adapted the stock config to this tree. |

The tests yielded no working 4.4.302 checkpoint to bound a regression.
Use the verified HMD 4.4.153 release as the TAS baseline for future work.

[gcc-55]: https://cdn.kernel.org/pub/tools/crosstool/files/bin/x86_64/5.5.0/
[hmd-x71]: https://github.com/HMD-OSS-Archive/android_kernel_nokia_x71/tree/Nokiax71_V1.18K
[tas-import]: https://github.com/LineageOS/android_kernel_nokia_sdm660/commit/b171377bb8b18af4507772c05a8fc9e26662109b
[lineage-20]: https://github.com/LineageOS/android_kernel_nokia_sdm660/commit/2abe836a583ee41b41f4fc5c254a0111e56d0668
