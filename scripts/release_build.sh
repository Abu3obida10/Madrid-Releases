#!/usr/bin/env bash
# Build the release APK unsigned, and refuse to hand back one that cannot name
# its own commit.
#
# Signing happens on the box that holds the key. This script never has the key,
# never asks for it, and never writes a signed file: it stops at an unsigned apk
# plus the facts a provenance.json needs.
#
# The build comes from a real git checkout, never a tarball: BuildConfig.GIT_REVISION
# is `git rev-parse --short=7 HEAD` at build time, and a tarball silently turns it
# into "unknown" - which is how 0.1.77 (177) shipped without being able to say
# what it was. scripts/check_git_revision.py is the stop for that, and it runs
# BEFORE anything is handed to the signer.
#
# Usage:
#   scripts/release_build.sh                          # clone build-tree, build, check, print facts
#   scripts/release_build.sh --ref 425dd32            # a specific commit or branch
#   scripts/release_build.sh --tree /path/to/checkout # an existing checkout, no clone
#   scripts/release_build.sh --tree ... --no-build    # check an existing build only
#
# Needs SOURCE_TOKEN (Contents: read on the source repo) only when it clones.
# Needs JAVA_HOME, ANDROID_HOME and a Gradle 8.9 for the build itself.
set -euo pipefail

REPO="Abu3obida10/Real-TV"
REF="build-tree"
TREE=""
BUILD=1
KEEP=0

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --ref) REF="$2"; shift 2 ;;
    --tree) TREE="$2"; shift 2 ;;
    --no-build) BUILD=0; shift ;;
    --keep) KEEP=1; shift ;;
    -h|--help) sed -n '2,26p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -z "${JAVA_HOME:-}" ] && [ -d /home/sandbox/toolchain/jdk17 ]; then
  export JAVA_HOME=/home/sandbox/toolchain/jdk17
fi
if [ -z "${ANDROID_HOME:-}" ] && [ -d /home/sandbox/toolchain/sdk ]; then
  export ANDROID_HOME=/home/sandbox/toolchain/sdk
  export ANDROID_SDK_ROOT="$ANDROID_HOME"
fi
GRADLE="${GRADLE:-}"
if [ -z "$GRADLE" ]; then
  if [ -x /home/sandbox/toolchain/gradle-8.9/bin/gradle ]; then
    GRADLE=/home/sandbox/toolchain/gradle-8.9/bin/gradle
  else
    GRADLE="$(command -v gradle || true)"
  fi
fi

CLEANUP=""
if [ -z "$TREE" ]; then
  : "${SOURCE_TOKEN:?SOURCE_TOKEN is not set: it needs Contents: read on $REPO}"
  TREE="$(mktemp -d)"
  CLEANUP="$TREE"
  # A real clone, full history for the ref, so `git rev-parse` and `git log` work.
  # The token is a git header, never part of a URL: a failed fetch prints the URL.
  auth=$(printf 'x-access-token:%s' "$SOURCE_TOKEN" | base64 -w0)
  git init -q "$TREE"
  git -C "$TREE" remote add origin "https://github.com/${REPO}.git"
  git -C "$TREE" config http.extraheader "AUTHORIZATION: basic ${auth}"
  # GitHub serves branches and tags by name, not arbitrary commit ids, so a
  # commit ref is fetched through the branches and checked out by id.
  if ! git -C "$TREE" fetch -q --no-tags origin "$REF" 2>/dev/null; then
    git -C "$TREE" fetch -q --no-tags origin
    git -C "$TREE" checkout -q --detach "$REF"
  else
    git -C "$TREE" checkout -q --detach FETCH_HEAD
  fi
fi

cleanup() {
  # An EXIT trap that ends on a false test rewrites the script's exit status to 1.
  if [ -n "$CLEANUP" ] && [ "$KEEP" = 0 ]; then rm -rf "$CLEANUP"; fi
  return 0
}
trap cleanup EXIT

if [ "$BUILD" = 1 ]; then
  [ -n "$GRADLE" ] || { echo "no gradle: set GRADLE or put gradle 8.9 on PATH" >&2; exit 2; }
  echo "== building $(git -C "$TREE" rev-parse --short=7 HEAD) in $TREE"
  ( cd "$TREE" && "$GRADLE" :launcher:assembleRelease --offline --no-daemon \
      --max-workers=1 --console=plain -PnoSigning )
fi

echo "== the apk must be able to name its commit, before anything signs it"
python3 "$HERE/check_git_revision.py" --tree "$TREE"

APK="$TREE/launcher/build/outputs/apk/release/launcher-release-unsigned.apk"
[ -f "$APK" ] || { echo "no unsigned apk at $APK" >&2; exit 1; }

BUILD_COMMIT="$(git -C "$TREE" rev-parse HEAD)"
CODE_COMMIT="$(git -C "$TREE" log -1 --format=%H -- launcher/src/main launcher/build.gradle || true)"
[ -n "$CODE_COMMIT" ] || CODE_COMMIT="$BUILD_COMMIT"
SHA="$(sha256sum "$APK" | cut -d' ' -f1)"
SIZE="$(stat -c%s "$APK")"

cat <<EOF

== unsigned apk, ready for the signer. Nothing here is signed.
$APK

provenance.json fields:
  "build_commit": "$BUILD_COMMIT",
  "code_commit":  "$CODE_COMMIT",
  "git_revision": "$(git -C "$TREE" rev-parse --short=7 HEAD)",
  "unsigned": { "sha256": "$SHA", "byte_size": $SIZE }

The signed half (signed.sha256, signed.byte_size, signer_sha256) comes from the
box that holds the key, read off the signed file with sha256sum and
apksigner verify --print-certs. Do not fill them in from memory.
EOF
