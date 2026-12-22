# Reproduce the PT3 development image

The [archived firmware](../firmware.json) was reproduced locally on Linux
x86-64 on 22 December 2026. Two clean builds produced identical binaries.
The [record](result.json) includes the recipe and target library hashes.
This is a build comparison only. No device was connected.

## Repeat the comparison

Use the project Python environment from [the workspace guide](../../START_HERE.md).
The tested host had Python 3.12.3, Git, Bash, Make, curl, GNU tar with xz,
GNU coreutils and zlib 1.3. Allow several GB of temporary storage.
From the repository root, populate the checkout once if absent.

```sh
. .venv/bin/activate
python -m quiver.firmware_source --fetch
```

With a verified checkout in place, run the comparison.

```sh
verification/firmware-build/rebuild.sh
```

The script verifies the Git tree and 21 submodules and requires a clean
source checkout including ignored files. It builds in a temporary copy,
downloads and verifies [two Arm distributions](archives.sha256), and
installs the [pinned Python dependencies](requirements.txt) in a temporary
environment. The default archive cache is `build/arm-cache`. Set
`ARM_CACHE` to a directory containing those archives to reuse a download.
The default parallelism is four jobs. Set `JOBS` to change it.
The build invokes upstream build scripts. It deletes its temporary copy on
exit and leaves the original firmware, checkout and host toolchain intact.

## Why the library versions matter

[Arrow PR 230](https://github.com/Arrow-air/project-quiver/pull/230)
identifies the Pixhawk6C target, Arm GNU Toolchain 14.3.Rel1 and
[five extra definitions](quiver.hwdef). No source patch was required
on the [pinned ArduPilot tree](../firmware-source.json).

| Build at revision 20622a39 | Image bytes | Result |
| --- | ---: | --- |
| Standard Linux toolchain, default target | 1,579,508 | Different |
| Linux toolchain with Arrow definitions | 1,644,156 | Different |
| Same settings with two target libraries from Arm's Darwin arm64 distribution | 1,644,188 | Exact image |

The archived image embeds four Newlib paths starting with
`/Volumes/data/`. Linux libraries embed `/data/`. Switching
`libc_nano.a` alone restored the length, but the bytes still differed.
Using the corresponding `libm.a` also restored the math function layout.
Both archives are from Arm's 14.3.Rel1 release. Only the two target
libraries under `thumb/v7e-m+dp/hard` come from the Darwin distribution.
All compiler executables are Linux binaries. This procedure establishes
a matching build, without identifying Arrow's exact host environment.

## Checks and limitations

- The raw binary and ABIN match byte for byte. The APJ from Waf has the
  same images and metadata, and lacks one final line feed. The script
  prints the original hash and compares a separate copy with that byte
  appended against the full archived APJ. It never rewrites the archive.
- GNU ld reported a LOAD segment with read, write and execute permissions.
  That warning remains open for embedded review. Reproducibility does
  not establish runtime correctness or the suitability of the development
  firmware for an aircraft.
- The [Python tests](../../src/tests/test_release_review.py) check recorded
  hashes and the newline difference. Only the script runs a new compiler build.

## Host regression and read-only linker trial

Run from the root with the verified checkout and the project environment active.
The host build also needs a native C++ compiler. Both scripts use disposable
source copies. The linker comparison uses GNU readelf.

```sh
python verification/firmware-build/host-tests.py --output build/host-regression
verification/firmware-build/rebuild.sh --readonly-trial
```

The [host record](host-tests.csv) contains **936 passing cases across 59 executables**.
The runner configures the upstream SITL debug target and runs the GoogleTest
executables in separate working directories. The first non-debug run had
13 failed cases in bitmask, math, double math and rotations. Those cases expect
the child process to abort. The [pinned implementation](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_InternalError/AP_InternalError.cpp#L17-L30)
enables that behavior in SITL with HAL_DEBUG_BUILD. The debug run used the
unmodified sources and retained every case. These are native library tests.
No PT3 flight simulation, controller execution or device I/O is covered.

GNU ld originally put startup, constructors, .text and .ARM.exidx into
one RWE load segment at 0x08020000. The only writable section there was the
160-byte INIT_ARRAY at 0x080202e0. The optional trial uses the standard
`.init_array` output name with the [READONLY attribute](https://sourceware.org/binutils/docs/ld/Output-Section-Type.html)
on the generated copy of common.ld. Marking the old name read-only alone
changed the section type to PROGBITS. The retained trial checks INIT_ARRAY
and the load flags, then performs the normal binary comparisons.

| Result | Reference | Read-only trial |
| --- | --- | --- |
| First LOAD | RWE | R E |
| Constructor table | constructors, WA | .init_array, A |
| Address and size | 0x080202e0, 0xa0 | 0x080202e0, 0xa0 |
| Binary, ABIN, APJ with final LF | Exact matches | Exact matches |

The [recorded segment comparison](linker.json) shows that the warning disappeared in the trial. The default upstream recipe still
emits it. The ELF metadata change says nothing about runtime memory protection.
The pinned checkout and archived packages remain unchanged.
