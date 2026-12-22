#!/usr/bin/env bash
# Installs pinned tools into .tools/bin. Usage: scripts/install-tools.sh gitleaks trivy
# Versions and hashes are in config/tools.txt. Nothing is unpacked before its hash is checked.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config="$root/config/tools.txt"
bin="$root/.tools/bin"

fail() {
  echo "install-tools: $*" >&2
  exit 1
}

[ "$#" -gt 0 ] || fail "name at least one tool"
[ "$(uname -s)-$(uname -m)" = "Linux-x86_64" ] || fail "only Linux x64 is supported"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

for tool in "$@"; do
  line="$(awk -v tool="$tool" '$1 == tool' "$config")"
  read -r _ version sha256 url extra <<<"$line" || true
  [ -n "$url" ] && [ -z "$extra" ] || fail "$tool needs one line in config/tools.txt: name version sha256 url"
  [[ "$sha256" =~ ^[0-9a-f]{64}$ ]] || fail "$tool has no valid SHA-256 in config/tools.txt"

  # Both tools print their version as the last word of the first line.
  if [ -x "$bin/$tool" ]; then
    installed="$("$bin/$tool" --version 2>/dev/null | awk 'NR == 1 { print $NF }')" || installed=""
    if [ "$installed" = "$version" ]; then
      echo "$tool $version is already installed"
      continue
    fi
  fi

  archive="$work/$tool.tar.gz"
  curl --proto '=https' --tlsv1.2 --retry 3 --max-time 300 -fsSL -o "$archive" "$url"
  actual="$(sha256sum "$archive" | cut -d ' ' -f 1)"
  [ "$actual" = "$sha256" ] || fail "$tool: SHA-256 mismatch, not installed
  expected $sha256
  got      $actual"

  mkdir -p "$bin" "$work/$tool"
  tar -xzf "$archive" -C "$work/$tool" --no-same-owner "$tool"
  # Copy, then rename, so a stopped run never leaves half a file in place.
  install -m 755 "$work/$tool/$tool" "$bin/.$tool.new"
  mv -f "$bin/.$tool.new" "$bin/$tool"
  echo "$tool $version installed in .tools/bin"
done
