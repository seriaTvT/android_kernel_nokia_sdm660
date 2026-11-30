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
