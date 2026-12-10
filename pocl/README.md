# PoCL binary distribution for PyOpenCL

`pocl-binary-distribution` provides a prebuilt CPU OpenCL runtime for use with
[PyOpenCL](https://documen.tician.de/pyopencl/), based on
[PoCL (Portable Computing Language)](https://portablecl.org/).
It lets you run OpenCL C kernels on your CPU without installing a system-wide
OpenCL implementation or building PoCL and LLVM yourself.

This release packages **PoCL 7.2**, built with **LLVM/Clang/LLD 22.1.8**.

## Installation

Install this package alongside PyOpenCL in the same Python environment:

```sh
python -m pip install pyopencl pocl-binary-distribution
```

The published wheels target **Linux x86-64 with glibc 2.17 or newer**
(`manylinux2014_x86_64`). Windows, macOS, other CPU architectures, and musl-based
Linux distributions such as Alpine are not supported by these wheels.

Use the PyOpenCL Linux wheel: its bundled OpenCL loader discovers the PoCL ICD
installed by this package. No root permissions or changes to
`/etc/OpenCL/vendors` are needed. Other OpenCL loaders, including system loaders,
may not discover this installation automatically.

## Usage

No import of `pocl_binary_distribution` is needed. Use PyOpenCL to find the PoCL
platform and create a CPU context:

```python
import pyopencl as cl

platform = next(
    p for p in cl.get_platforms()
    if p.name == "Portable Computing Language"
)
device = platform.get_devices(device_type=cl.device_type.CPU)[0]
context = cl.Context([device])
queue = cl.CommandQueue(context)
print(device.name)
```

You can then build and execute OpenCL C kernels with PyOpenCL as usual. The wheel
bundles the runtime compiler, linker support, kernel bitcode, and private headers;
a system compiler or linker is not required for kernel compilation.

## Scope and limitations

- This is a **CPU-only** build. It does not provide GPU drivers or enable PoCL's
  GPU and remote backends.
- SPIR-V input support is not enabled; use OpenCL C source kernels.
- OpenCL feature and extension availability depends on the CPU and build
  configuration. Query the device through PyOpenCL rather than assuming that
  every OpenCL 3.0 feature is available.
- This package provides the native runtime, not Python OpenCL bindings.
  Install PyOpenCL separately, as shown above.

## Project links and licenses

Build scripts, release automation, and packaging issues are maintained in
[isuruf/ocl-wheels](https://github.com/inducer/ocl-wheels).
For PoCL runtime documentation and upstream development, see
[portablecl.org](https://portablecl.org/).

PoCL is MIT-licensed. The wheel includes license notices for PoCL and its bundled
dependencies under `pocl_binary_distribution/.libs/share/pocl/licenses`.
