#!/usr/bin/env bash
# Complete AMD GPU-PV SRMD runtime with an isolated, verified NCNN SDK.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'Requires Linux x86_64' >&2; exit 1; }
sdk=ncnn-20261020-ubuntu-2604-shared
model=srmd-ncnn-vulkan-20220728-ubuntu
tmp=$(mktemp -d)
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
fetch() {
    local folder=$1 digest=$2 url=$3
    curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "$url" -o "$tmp/$folder.zip"
    echo "$digest  $tmp/$folder.zip" | sha256sum -c -
    unzip -qo "$tmp/$folder.zip" -d "$tmp"
    mkdir -p "$folder"
    cp -a "$tmp/$folder/." "$folder/"
}
fetch "$sdk" a774d2f4f75598f4849600c0a1e15f9e59b0460ce79cae905a90cabef7448c9e \
  "https://github.com/Tencent/ncnn/releases/download/20261020/$sdk.zip"
fetch "$model" 0020a65e2b4e183ce469c11734656035203cc6597bf42a1277abf0fbef610a6c \
  "https://github.com/nihui/srmd-ncnn-vulkan/releases/download/20220728/$model.zip"
chmod +x "$model/srmd-ncnn-vulkan"
g++ -std=c++17 -O3 -I"$sdk/include/ncnn" srmd.cpp -L"$sdk/lib" -lncnn "-Wl,-rpath,\$ORIGIN/$sdk/lib" -o srmd.new
mv -f srmd.new srmd
