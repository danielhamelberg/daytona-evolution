#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
target="$root/vendor/Keisho"
keisho_revision=64950ba0abb39a94155356b342f4d1ef34007ac0
xbrz_revision=a2d8dce723e8fab548bf8460b46eeebfc64abca6
if test -e "$target"; then
    printf 'Refusing to overwrite existing dependency checkout: %s\n' "$target" >&2
    exit 1
fi
mkdir -p "$target"
git -C "$target" init
git -C "$target" remote add origin https://github.com/Keisho-Emu/Keisho.git
git -C "$target" fetch --depth 1 origin "$keisho_revision"
git -C "$target" checkout --detach FETCH_HEAD
test "$(git -C "$target" rev-parse HEAD)" = "$keisho_revision"
git -C "$target" apply --check "$root/patches/keisho-daytona.patch"
git -C "$target" apply "$root/patches/keisho-daytona.patch"
git -C "$target" submodule update --init --depth 1 3rdparty/miniz
mkdir -p "$target/3rdparty/xbrz"
git -C "$target/3rdparty/xbrz" init
git -C "$target/3rdparty/xbrz" remote add origin https://github.com/atheros/xbrzscale.git
git -C "$target/3rdparty/xbrz" fetch --depth 1 origin "$xbrz_revision"
git -C "$target/3rdparty/xbrz" checkout --detach FETCH_HEAD
test "$(git -C "$target/3rdparty/xbrz" rev-parse HEAD)" = "$xbrz_revision"
cmake -S "$root/tests/native" -B "$root/build/native-tests" -DCMAKE_BUILD_TYPE=Release
cmake --build "$root/build/native-tests" --parallel 2
