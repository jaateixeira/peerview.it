#!/usr/bin/env bash
# Puts the prebuilt PDF.js library into static/vendor/pdfjs (ADR 0032). No Node needed:
# the package comes from the npm registry with curl and is checked against its SHA-512.
# To update: change VERSION and INTEGRITY (from `npm view pdfjs-dist@X dist.integrity`, or the
# registry page), run this script, then run the acceptance tests.
set -euo pipefail

VERSION=6.5.438
INTEGRITY="sha512-vg8Pw1x+AFKy4AMDvhuWl5cOYV8d698UoEANoFFhc79hqXDnZQqnOXoxw3HG907WHOg1JYOvLhP756boddFxpA=="
URL="https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-$VERSION.tgz"
HERE=$(cd "$(dirname "$0")/.." && pwd)
DEST="$HERE/src/peerview/adapters/web/static/vendor/pdfjs"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL "$URL" -o "$work/pdfjs.tgz"
got="sha512-$(openssl dgst -sha512 -binary "$work/pdfjs.tgz" | base64 -w0)"
if [ "$got" != "$INTEGRITY" ]; then
  echo "checksum mismatch for pdfjs-dist $VERSION: got $got" >&2
  exit 1
fi
tar -xzf "$work/pdfjs.tgz" -C "$work"
pkg="$work/package"

rm -rf "$DEST"
mkdir -p "$DEST/wasm"
cp "$pkg/LICENSE" "$pkg/build/pdf.min.mjs" "$pkg/build/pdf.worker.min.mjs" "$DEST/"
cp -r "$pkg/cmaps" "$pkg/standard_fonts" "$pkg/iccs" "$DEST/"
# Image decoders and colour management, with their licences. Not the QuickJS scripting engine:
# peerview.it runs no script a PDF carries.
for f in jbig2.wasm jbig2_nowasm_fallback.js openjpeg.wasm openjpeg_nowasm_fallback.js \
  qcms_bg.wasm LICENSE_JBIG2 LICENSE_OPENJPEG LICENSE_PDFJS_JBIG2 LICENSE_PDFJS_OPENJPEG \
  LICENSE_PDFJS_QCMS LICENSE_QCMS; do
  cp "$pkg/wasm/$f" "$DEST/wasm/"
done
echo "$VERSION" > "$DEST/VERSION"
echo "PDF.js $VERSION is in $DEST"
