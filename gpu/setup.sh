#!/usr/bin/env bash
# Native and image builds share the same fixed Mesa, NCNN and shader sources.
set -euo pipefail
cd "$(dirname "$0")"
here=$(pwd -P)
build_only=0
if [[ "${1:-}" == --build-only ]]; then build_only=1; shift; fi
if (( $# )); then echo "Usage: $0 [--build-only]" >&2; exit 2; fi
if [[ $(uname -sm) != 'Linux x86_64' || ( $build_only == 0 && ! -c /dev/dxg ) ]]; then
  echo "Requires Linux x86_64 with GPU-PV and /dev/dxg. See gpu/README.md." >&2
  exit 1
fi
for tool in curl uv gcc g++ apt-get dpkg-deb python3 unzip; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
tmp=$(mktemp -d)
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
cd "$tmp"
curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' \
  https://archive.mesa3d.org/mesa-26.0.8.tar.xz -o mesa.tar.xz
echo 'caf1c0061a68e88dfa74967a7e780c0e85d65b6c4e334cd69095a5dc54ad78bc  mesa.tar.xz' | sha256sum -c -
tar xf mesa.tar.xz
# Download from the host's signed APT indexes, then unpack only inside the build directory.
apt-get download bison flex m4 pkgconf pkgconf-bin libpkgconf7 directx-headers-dev \
  libvulkan-dev glslang-tools vulkan-tools libelf-dev libelf1t64 libdrm-dev \
  libdrm2 zlib1g-dev libexpat1-dev libzstd-dev
for pkg in *.deb; do dpkg-deb -x "$pkg" sys; done
uv venv --python 3.12 tools
uv pip install --python tools/bin/python meson==1.12.1 ninja==1.13.2 mako==1.4.3 pyyaml==6.0.5 packaging==26.4 ply==3.11
lib=$tmp/sys/usr/lib/x86_64-linux-gnu
# Debian's headers use a capitalized .pc name. Mesa asks for lower case.
ln -s DirectX-Headers.pc "$lib/pkgconfig/directx-headers.pc"
for so in z.so.1 expat.so.1 zstd.so.1 vulkan.so.1; do
  ln -sf "/usr/lib/x86_64-linux-gnu/lib$so" "$lib/lib${so%.1}"
done
export PATH="$tmp/tools/bin:$tmp/sys/usr/bin:$PATH"
export LD_LIBRARY_PATH="$lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PKG_CONFIG_SYSROOT_DIR="$tmp/sys"
export PKG_CONFIG_LIBDIR="$lib/pkgconfig"
export BISON_PKGDATADIR="$tmp/sys/usr/share/bison"
export C_INCLUDE_PATH="$tmp/sys/usr/include:$tmp/sys/usr/include/x86_64-linux-gnu"
export CPLUS_INCLUDE_PATH="$C_INCLUDE_PATH"
meson setup build mesa-26.0.8 --prefix="$here/dzn" --libdir=lib \
  --wrap-mode=nofallback --buildtype=release -Doptimization=1 \
  -Dplatforms= -Dgallium-drivers= -Dvulkan-drivers=microsoft-experimental \
  -Dllvm=disabled -Dopengl=false -Dgles1=disabled -Dgles2=disabled \
  -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dglvnd=disabled \
  -Dgallium-va=disabled -Dvideo-codecs= -Dbuild-tests=false
ninja -C build -j "${JOBS:-4}" install
cp "$here/dzn/share/vulkan/icd.d/dzn_icd.x86_64.json" "$here/dzn/share/vulkan/icd.d/dzn_icd.json"
glslangValidator -V "$here/probe.comp" -o "$here/probe.spv"
gcc "$here/probe.c" -l:libvulkan.so.1 -o "$here/probe"
cp sys/usr/bin/vulkaninfo "$here/dzn/bin/vulkaninfo"
cd "$here"
unset LD_LIBRARY_PATH
if (( ! build_only )); then ./test-compute; fi
../ncnn/build.sh
