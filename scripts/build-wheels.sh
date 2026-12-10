#!/bin/bash
set -e -x -o pipefail

POCL_VERSION=7.2
LLVM_VERSION=22.1.8
OCLGRIND_LLVM_VERSION=14.0.6
BUILD_OCLGRIND=${BUILD_OCLGRIND:-1}
BUILD_JOBS=${BUILD_JOBS:-16}
PYTHON_PREFIX=/opt/python/cp310-cp310
export PATH="$PYTHON_PREFIX/bin:$PATH"

mkdir -p /deps
cd /deps
mkdir -p licenses/pocl licenses/oclgrind

yum install -y git xz ruby
python -m pip install "cmake==3.31.6" "auditwheel==6.4.2"

# OCL ICD loader (the wheel uses PyOpenCL's loader at runtime).
git clone --depth 1 --branch v2.3.1 https://github.com/OCL-dev/ocl-icd
pushd ocl-icd
autoreconf -i
chmod +x configure
./configure --prefix=/usr
make -j"$BUILD_JOBS"
make install
popd

# Autoconf defaults to /usr/lib, outside the x86-64 image's pkg-config path.
export PKG_CONFIG_PATH="/usr/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
pkg-config --atleast-version=2.3.0 ocl-icd

# libhwloc for pocl
curl --fail -L -O https://download.open-mpi.org/release/hwloc/v2.0/hwloc-2.0.3.tar.gz
tar -xf hwloc-2.0.3.tar.gz
pushd hwloc-2.0.3
./configure --disable-cairo --disable-opencl --disable-cuda --disable-nvml \
    --disable-gl --disable-libudev --disable-libxml2 --disable-pci
make -j"$BUILD_JOBS"
make install
cp COPYING /deps/licenses/pocl/HWLOC.COPYING
popd

build_llvm() {
    local version=$1 prefix=$2
    curl --fail -L -O "https://github.com/llvm/llvm-project/releases/download/llvmorg-${version}/llvm-project-${version}.src.tar.xz"
    tar -xf "llvm-project-${version}.src.tar.xz"
    cmake -S "llvm-project-${version}.src/llvm" -B "llvm-project-${version}.src/build" \
        -DPYTHON_EXECUTABLE="$PYTHON_PREFIX/bin/python" \
        -DPython3_EXECUTABLE="$PYTHON_PREFIX/bin/python" \
        -DCMAKE_INSTALL_PREFIX="$prefix" \
        -DCMAKE_INSTALL_LIBDIR=lib \
        -DCMAKE_BUILD_TYPE=Release \
        -DBUILD_SHARED_LIBS=OFF \
        -DLLVM_TARGETS_TO_BUILD=host \
        -DLLVM_ENABLE_PROJECTS="clang;lld" \
        -DLLVM_ENABLE_PIC=ON \
        -DLLVM_ENABLE_RTTI=ON \
        -DLLVM_BUILD_LLVM_DYLIB=OFF \
        -DLLVM_LINK_LLVM_DYLIB=OFF \
        -DCLANG_LINK_CLANG_DYLIB=OFF \
        -DLLVM_INCLUDE_TESTS=OFF \
        -DLLVM_INCLUDE_UTILS=ON \
        -DLLVM_INCLUDE_DOCS=OFF \
        -DLLVM_INCLUDE_EXAMPLES=OFF \
        -DLLVM_INCLUDE_BENCHMARKS=OFF \
        -DLLVM_ENABLE_TERMINFO=OFF \
        -DLLVM_ENABLE_LIBEDIT=OFF \
        -DLLVM_ENABLE_LIBXML2=OFF \
        -DLLVM_ENABLE_ZLIB=OFF \
        -DLLVM_ENABLE_ZSTD=OFF \
        -DLLVM_ENABLE_CURL=OFF \
        -DLLVM_ENABLE_LIBPFM=OFF
    cmake --build "llvm-project-${version}.src/build" --parallel "$BUILD_JOBS"
    cmake --install "llvm-project-${version}.src/build"
}

build_llvm "$LLVM_VERSION" /opt/llvm-pocl
cp "llvm-project-${LLVM_VERSION}.src/llvm/LICENSE.TXT" /deps/licenses/pocl/LLVM_LICENSE.txt

git clone --depth 1 --branch "v$POCL_VERSION" https://github.com/pocl/pocl
# These install directories encode the final wheel's library-to-data relationship.
cmake -S pocl -B pocl/build \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=/deps/pocl-install \
    -DCMAKE_INSTALL_LIBDIR=pyopencl/.libs \
    -DCMAKE_INSTALL_DATADIR=pocl_binary_distribution/.libs/share \
    -DLLVM_DIR=/opt/llvm-pocl/lib/cmake/llvm \
    -DSTATIC_LLVM=ON \
    -DINSTALL_OPENCL_HEADERS=OFF \
    -DKERNELLIB_HOST_CPU_VARIANTS=distro \
    -DENABLE_HOST_CPU_DEVICES=ON \
    -DENABLE_LOADABLE_DRIVERS=OFF \
    -DENABLE_RELOCATION=ON \
    -DENABLE_POCL_BUILDING=OFF \
    -DENABLE_ICD=ON \
    -DPOCL_ICD_ABSOLUTE_PATH=OFF \
    -DENABLE_SPIRV=OFF \
    -DENABLE_TESTS=OFF \
    -DENABLE_EXAMPLES=OFF \
    -DENABLE_POCLCC=OFF \
    -DENABLE_LLVM_FILECHECKS=OFF \
    -DCMAKE_DISABLE_FIND_PACKAGE_onnxruntime=ON \
    -DCMAKE_DISABLE_FIND_PACKAGE_LIBJPEG_TURBO=ON \
    -DCMAKE_DISABLE_FIND_PACKAGE_OpenCV=ON \
    2>&1 | tee pocl-configure.log

# PoCL can override ENABLE_ICD=ON when loader detection fails, producing
# libOpenCL.so instead of the libpocl.so required by the wheel.
grep -q '^-- ENABLE_ICD: ON$' pocl-configure.log
# Without in-process LLD, installed wheels would need a system linker/toolchain.
grep -q 'CPU_USE_LLD_LINK: ON' pocl-configure.log
cmake --build pocl/build --parallel "$BUILD_JOBS"
cmake --install pocl/build
test -f /deps/pocl-install/pyopencl/.libs/libpocl.so
cp pocl/COPYING /deps/licenses/pocl/POCL.COPYING
cp pocl/LICENSE.with.3rdparty /deps/licenses/pocl/POCL_3RDPARTY_LICENSE.txt

python -m pip wheel /io/pocl -w wheelhouse/ --no-deps

if [ "$BUILD_OCLGRIND" = 1 ]; then
    # The pinned Oclgrind predates LLVM 18; keep its original toolchain separate.
    build_llvm "$OCLGRIND_LLVM_VERSION" /opt/llvm-oclgrind
    cp "llvm-project-${OCLGRIND_LLVM_VERSION}.src/llvm/LICENSE.TXT" /deps/licenses/oclgrind/LLVM_LICENSE.txt
    git clone https://github.com/jrprice/Oclgrind
    pushd Oclgrind
    git checkout --detach accf518f8623548417c344a0193aa9b531cc9486
    git apply /io/patches/oclgrind-21.10-paths.diff
    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DLIBDIR_SUFFIX="" \
        -DCMAKE_INSTALL_PREFIX=/usr/local \
        -DLLVM_DIR=/opt/llvm-oclgrind/lib/cmake/llvm \
        -DCLANG_ROOT=/opt/llvm-oclgrind
    cmake --build build --parallel "$BUILD_JOBS"
    cmake --install build
    cp LICENSE /deps/licenses/oclgrind/OCLGRIND_LICENSE.txt
    popd
    python -m pip wheel /io/oclgrind -w wheelhouse/ --no-deps
fi

python /io/scripts/fix-wheel.py
