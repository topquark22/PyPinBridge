#!/usr/bin/env bash
# Linux/Unix PTY-based cross-client conformance test.
set -euo pipefail

if [[ $# != 2 ]]; then
  echo "Usage: $0 PINBRIDGE_SOURCE TINYCBOR_SOURCE" >&2
  exit 2
fi
root=$(cd "$(dirname "$0")/../.." && pwd)
pinbridge=$(cd "$1" && pwd)
tinycbor=$(cd "$2" && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
bash "$pinbridge/tests/stage-tinycbor.sh" "$tinycbor" "$build/TinyCBOR"
cbor="$build/TinyCBOR/src"
flags=(-DARDUINO=10819 -DTINYCBOR_PROFILE=TINYCBOR_PROFILE_MINIMAL -DTINYCBOR_MAX_RECURSIONS=8)
objects=()
for src in "$cbor"/*.c; do
  obj="$build/$(basename "$src").o"
  "${CC:-gcc}" -std=c99 -Wall -Wextra -Werror=implicit-function-declaration \
    "${flags[@]}" -I"$cbor" -c "$src" -o "$obj"
  objects+=("$obj")
done
cppflags=(-std=c++11 -Wall -Wextra -Werror -pedantic "${flags[@]}"
  -DARDUINO_AVR_NANO -D__AVR_ATmega328P__
  -I"$pinbridge/src" -I"$pinbridge/tests/native/mock" -I"$cbor")
"${CXX:-g++}" "${cppflags[@]}" -pthread \
  "$root/tests/smpclient/server.cpp" "$pinbridge"/src/*.cpp "$pinbridge"/src/detail/*.cpp \
  "${objects[@]}" -o "$build/server"
"${PYTHON:-python3}" "$root/tests/smpclient/interop.py" "$build/server"
