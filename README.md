# ocl-wheels

OpenCL binary distributions for Python/PyOpenCL.

PyOpenCL's Linux wheels provide an OpenCL ICD loader which discovers system
ICDs in `/etc/OpenCL/vendors` and wheel-provided ICDs in
`<site-packages>/pyopencl/.libs`. The `pocl-binary-distribution` and
`oclgrind-binary-distribution` packages install their ICDs in the latter directory,
so users do not need root permissions or a system-wide OpenCL installation.

## Building

The default build produces x86-64 manylinux2014 wheels for **PoCL 7.2** and the
existing Oclgrind revision:

```sh
scripts/run_docker_build.sh
```

To build only PoCL (avoiding a second LLVM build):

```sh
BUILD_OCLGRIND=0 scripts/run_docker_build.sh
```

Wheels are written to `wheelhouse/`. `BUILD_JOBS` controls parallel compilation
(default: 16); reduce it if LLVM compilation runs out of memory. `DOCKER_IMAGE`
overrides the default `quay.io/pypa/manylinux2014_x86_64` image. The scripts expect
a yum-based manylinux image with `/opt/python/cp310-cp310` available. Builds
require network access and substantial disk space and memory for LLVM.

### PoCL configuration

PoCL 7.2 requires LLVM 18 or newer. This build pins LLVM/Clang/LLD **22.1.8**,
links them statically into the runtime, and uses PoCL's upstream in-process LLD
support instead of the old `pocl-gh708.patch`. Configuration fails if that LLD
support is not enabled: an installed wheel should not need a system compiler or
linker to compile OpenCL C kernels.

The build enables CPU devices with distribution kernel-library variants and
incorporates the drivers into `libpocl`. GPU/remote drivers and SPIR-V input are
not enabled. The build explicitly exposes the ICD loader's `/usr/lib/pkgconfig`
directory to pkg-config and checks that PoCL keeps ICD support enabled. PoCL can
otherwise override `ENABLE_ICD=ON` and build `libOpenCL.so` instead of the
`libpocl.so` required by the wheel.

PoCL is staged under `/deps/pocl-install` with the same relative layout as the
installed wheel:

```text
pyopencl/.libs/libpocl-<hash>.so
pocl_binary_distribution/.libs/share/pocl/
```

PoCL's relocation support uses this library-to-data relationship to find the
bundled kernel bitcode and private compilation headers after installation.
Keep these paths in `scripts/build-wheels.sh` and `scripts/fix-wheel.py` in sync.

Oclgrind is deliberately left at its existing revision and built against a
separate LLVM **14.0.6** installation. Updating its toolchain requires a separate
Oclgrind update; it cannot simply use PoCL's newer LLVM.

## Validation

Run the wheel-repair unit tests without building native dependencies:

```sh
python3 -B -m unittest discover -s scripts -p 'test_*.py'
shellcheck scripts/build-wheels.sh scripts/run_docker_build.sh
```

Before publishing, install the repaired PoCL wheel and PyOpenCL in a **fresh
environment outside the build container**, with no system PoCL or compiler/linker
installed, then run:

```sh
python -m pip install pyopencl wheelhouse/pocl_binary_distribution-7.2-*.whl
python scripts/smoke-test-pocl.py
```

The smoke test requires PoCL 7.2 to be discovered by PyOpenCL, compiles an OpenCL C
kernel with a fresh cache, executes math builtins and `printf`, and checks the
result. Running outside the build container also tests relocation without the
staged data or LLVM installation masking missing wheel contents. If both wheels
are built, also test using PoCL and Oclgrind in the same process before publishing.

## GitHub Actions and PyPI releases

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs ShellCheck, shell and
Python syntax checks, wheel-repair unit tests, and a commit whitespace check on
branch pushes and pull requests. After these checks pass, CI builds the PoCL
manylinux2014 x86-64 wheel, checks its metadata, and runs the kernel smoke test
in a separate Python container with no build toolchain or staged PoCL files.
The smoke-test process also has an empty executable search path. Successful
builds retain the wheel as a GitHub Actions artifact.

Pushing a `v<version>` tag (for example, `v7.2`) runs the same verification and
additionally uploads the wheel to PyPI after it succeeds. Branch pushes and pull
requests never publish to PyPI. The tag must exactly match
both the package version and the built wheel's version. Use a new, unpublished
package version for each release: PyPI does not allow replacing uploaded files.

The workflow publishes **only `pocl-binary-distribution`**. It sets
`BUILD_OCLGRIND=0` and does not rebuild or republish the unchanged Oclgrind
package. A manual **Run workflow** invocation builds and tests a wheel and
retains it as a GitHub Actions artifact, but does not publish it. Native builds
compile LLVM from source and can take several hours; CI limits compilation to
two parallel jobs to reduce memory pressure.

### One-time trusted-publishing setup

No PyPI API token or GitHub secret is needed. Before the first release:

1. In the GitHub repository settings, create an environment named **`pypi`**.
   Consider requiring a maintainer's approval and limiting deployment to release
   tags. Protect release tag creation with a repository ruleset as appropriate.
2. In PyPI's settings for **`pocl-binary-distribution`**, add a **GitHub trusted
   publisher** with:
   - **Owner:** the GitHub user or organization that owns this repository.
   - **Repository:** this repository's name (`ocl-wheels` unless renamed).
   - **Workflow filename:** `ci.yml` (not its full path or display name).
   - **Environment name:** `pypi`.
3. If the PyPI project does not yet exist, configure the same details as a
   [pending trusted publisher](https://docs.pypi.org/trusted-publishers/adding-a-publisher/).

After updating versions, commit the release changes and push a matching
`v<version>` tag pointing to that revision. The publishing job requests a
short-lived PyPI credential through GitHub OIDC (`id-token: write`); the check
and build jobs have only read access to repository contents. GitHub/PyPI setup
must match the repository actually running the workflow, including for forks.

## Updating versions

For PoCL, update:

1. The version in `pocl/pocl_binary_distribution/__init__.py` and `pocl/setup.py`.
2. `POCL_VERSION` and, if needed, `LLVM_VERSION` in `scripts/build-wheels.sh`.
3. The expected release in `scripts/smoke-test-pocl.py` and this README.

Check the release's LLVM requirements and relocation/linker options, not just
its version number. Oclgrind's revision and separate LLVM version are pinned in
`scripts/build-wheels.sh` as well.
