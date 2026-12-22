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
