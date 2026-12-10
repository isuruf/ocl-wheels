"""Compile and execute a kernel using an installed PoCL wheel and a fresh cache."""

import os
import tempfile


def main():
    # Set this before importing PyOpenCL or initializing PoCL.
    with tempfile.TemporaryDirectory(prefix="pocl-wheel-cache-") as cache:
        os.environ["POCL_CACHE_DIR"] = cache
        os.environ["PYOPENCL_NO_CACHE"] = "1"

        import numpy as np
        import pyopencl as cl

        platforms = [
            platform for platform in cl.get_platforms()
            if platform.name == "Portable Computing Language"
        ]
        if not platforms:
            raise RuntimeError("The installed PoCL ICD was not discovered by PyOpenCL")
        platform, = platforms
        if "PoCL 7.2" not in platform.version:
            raise RuntimeError(f"Expected PoCL 7.2, found {platform.version}")
        device = platform.get_devices(device_type=cl.device_type.CPU)[0]
        context = cl.Context([device])
        queue = cl.CommandQueue(context)
        program = cl.Program(context, """
            __kernel void compute(__global const float *x, __global float *y)
            {
                size_t i = get_global_id(0);
                y[i] = sin(x[i]) + sqrt(x[i] + 1.0f);
                if (i == 0)
                    printf("PoCL wheel kernel executed\\n");
            }
        """).build()
        x = np.linspace(0, 1, 128, dtype=np.float32)
        y = np.empty_like(x)
        flags = cl.mem_flags
        x_buffer = cl.Buffer(context, flags.READ_ONLY | flags.COPY_HOST_PTR, hostbuf=x)
        y_buffer = cl.Buffer(context, flags.WRITE_ONLY, y.nbytes)
        program.compute(queue, x.shape, None, x_buffer, y_buffer)
        cl.enqueue_copy(queue, y, y_buffer).wait()
        np.testing.assert_allclose(y, np.sin(x) + np.sqrt(x + 1), rtol=1e-5, atol=1e-6)
        print(f"Passed: {platform.version} on {device.name}")


if __name__ == "__main__":
    main()
