#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
  echo "Usage: $0 <screen-recording>" >&2
  exit 2
fi

root="$(cd -- "$(dirname -- "$0")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT

ffmpeg -hide_banner -loglevel error -i "$1" -vf fps=12 -an -sn "$scratch/frame-%08d.png"
javac -encoding UTF-8 -d "$scratch" \
  "$root"/app/src/main/java/com/bielhazzard/mobile/nav/*.java \
  "$root"/app/src/test/java/com/bielhazzard/mobile/nav/SceneReplay.java
java -cp "$scratch" com.bielhazzard.mobile.nav.SceneReplay "$scratch"
