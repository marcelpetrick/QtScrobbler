#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Build the Linux QtBase kit with the official Qt 6.12.1 security fixes.
set -euo pipefail

if [[ $# -ne 3 ]]; then
    echo "Usage: $0 NEW_QTBASE_PREFIX NEW_REPORT_DIR /path/to/Qt/6.12.1/gcc_64/bin/lrelease" >&2
    exit 2
fi

version=6.12.1
base=https://download.qt.io/official_releases/qt/6.12
archive="qtbase-everywhere-src-${version}.tar.xz"
font_patch=CVE-2026-124650-qtbase-6.12.diff
http2_patch=CVE-2026-134946-qtbase-6.12-0002.diff

if [[ -e "$1" || -L "$1" || -e "$2" || -L "$2" ]]; then
    echo "Qt prefix and report directory must be new paths" >&2
    exit 1
fi
prefix=$(realpath -m -- "$1")
reports=$(realpath -m -- "$2")
lrelease=$(realpath -e -- "$3")
if [[ "$reports/" == "$prefix/"* || "$prefix/" == "$reports/"* ]]; then
    echo "Qt prefix and report directory must be separate" >&2
    exit 1
fi
[[ -x "$lrelease" && "$("$lrelease" -version 2>&1)" == "lrelease version $version" ]] || {
    echo "The reference lrelease must be the official Qt $version executable" >&2
    exit 1
}

# Run from the source root. Inside another Git work tree, "git apply" skips every path
# and still succeeds, so stop repository discovery and prove that the source changed.
apply_production_patch() {
    local patch=$1 changes
    GIT_CEILING_DIRECTORIES=$(cd .. && pwd -P)
    export GIT_CEILING_DIRECTORIES
    changes=$(git apply --numstat --include='src/**' "$patch")
    if [[ -z "$changes" ]]; then
        echo "Patch selects no production source: $patch" >&2
        return 1
    fi
    printf '%s\n' "$changes"
    git apply --verbose --include='src/**' "$patch"
    git apply --reverse --check --include='src/**' "$patch"
    if git apply --check --include='src/**' "$patch" 2>/dev/null; then
        echo "Patch did not change the source: $patch" >&2
        return 1
    fi
}

parent=$(dirname "$prefix")
mkdir -p -- "$parent" "$reports"
work=$(mktemp -d -- "$parent/.qtscrobbler-patched-qt.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"

curl --fail --silent --show-error --location --retry 3 "$base/$version/submodules/$archive" -o "$archive"
for patch_name in "$font_patch" "$http2_patch"; do
    curl --fail --silent --show-error --location --retry 3 "$base/$patch_name" -o "$patch_name"
done
sha256sum --strict --check <<'HASHES' | tee "$reports/qt-source-and-patches.txt"
cd837bb9fd631e20439a04eaa0c2f252f19ad92fdf5adf10229d0fbc2fab2d53  qtbase-everywhere-src-6.12.1.tar.xz
812f1e21def071abf5289fb6a117c055bafcbece00c1b7a16426d5a32cae1e40  CVE-2026-124650-qtbase-6.12.diff
a15984e72363a52334c0c15965e61dc7bc1c33e53a752b2365cdef247b62caf8  CVE-2026-134946-qtbase-6.12-0002.diff
HASHES

tar -xJf "$archive"
source_dir="$work/qtbase-everywhere-src-$version"
(
    cd "$source_dir"
    # The companion HTTP/2 patch and non-production hunks only modify upstream tests.
    for patch_name in "$font_patch" "$http2_patch"; do
        apply_production_patch "$work/$patch_name"
    done
) 2>&1 | tee "$reports/qt-patch-application.txt"

if [[ -n "${QTSCROBBLER_QT_SOURCE_ARCHIVE:-}" ]]; then
    tar -cJf "$QTSCROBBLER_QT_SOURCE_ARCHIVE" -C "$work" "$(basename "$source_dir")"
fi

mkdir "$work/build"
cd "$work/build"
"$source_dir/configure" -prefix "$prefix" -release -shared \
    -opensource -confirm-license -nomake examples -nomake tests \
    -xcb -xcb-xlib -fontconfig -icu -openssl-runtime -dbus-linked -feature-sql-sqlite \
    -- -DQT_FORCE_CMP0156_TO_NEW=ON -DFEATURE_wayland_client=ON \
    -DFEATURE_wayland_client_xdg_shell=ON 2>&1 | tee "$reports/qt-configure.log"
cmake --build . --parallel "${QTSCROBBLER_JOBS:-4}" 2>&1 | tee "$reports/qt-build.log"
DESTDIR="$work/staging" cmake --install . 2>&1 | tee "$reports/qt-install.log"
staged="$work/staging$prefix"

# Linguist is built outside QtBase. Use the reference kit's compiler for catalogs only.
printf '#!/usr/bin/env bash\nexec %q "$@"\n' "$lrelease" > "$staged/bin/lrelease"
chmod +x "$staged/bin/lrelease"
for artifact in bin/qmake lib/libQt6Gui.so.6 lib/libQt6Network.so.6 lib/libQt6Widgets.so.6 \
    lib/cmake/Qt6Test/Qt6TestConfig.cmake plugins/platforms/libqoffscreen.so \
    plugins/platforms/libqxcb.so plugins/platforms/libqwayland.so \
    plugins/wayland-shell-integration/libxdg-shell.so plugins/sqldrivers/libqsqlite.so \
    plugins/tls/libqopensslbackend.so; do
    test -f "$staged/$artifact"
done
(
    cd "$staged"
    test "$(bin/qmake -query QT_VERSION)" = "$version"
    bin/lrelease -version
    sha256sum -- lib/libQt6Gui.so.6 lib/libQt6Network.so.6 > qt-patched-runtime.sha256
    sha256sum -- "$lrelease"
    for binary in bin/qmake plugins/platforms/libqxcb.so plugins/platforms/libqoffscreen.so \
        plugins/platforms/libqwayland.so plugins/wayland-shell-integration/libxdg-shell.so \
        plugins/sqldrivers/libqsqlite.so plugins/tls/libqopensslbackend.so; do
        printf '\n%s\n' "$binary"
        ldd "$binary"
    done
) 2>&1 | tee "$reports/qt-runtime.txt"
if grep -q '=> not found' "$reports/qt-runtime.txt"; then
    echo "Patched Qt runtime has unresolved shared libraries" >&2
    exit 1
fi

{
    printf 'QtBase %s\nOfficial source and production patches at %s\n' "$version" "$base"
    cat "$reports/qt-source-and-patches.txt" "$staged/qt-patched-runtime.sha256"
} | tee "$staged/qt-patch-provenance.txt" "$reports/qt-patch-provenance.txt"

if [[ -e "$prefix" || -L "$prefix" ]]; then
    echo "Qt prefix appeared during the build: $prefix" >&2
    exit 1
fi
mv -T -- "$staged" "$prefix"
test "$("$prefix/bin/qmake" -query QT_INSTALL_PREFIX)" = "$prefix"
echo "Patched QtBase $version installed at $prefix"
