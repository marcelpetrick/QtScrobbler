#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Build the patched QtBase 6.12.1 Windows SDK natively with the verified MinGW kit.
set -euo pipefail

if [[ $# -ne 3 ]]; then
    echo "Usage: $0 BOOTSTRAP_SDK QT_PREFIX BUILD_DIR" >&2
    exit 2
fi

bootstrap=$(cygpath -au "$1")
prefix=$(cygpath -au "$2")
work=$(cygpath -au "$3")
mingw="$bootstrap/Tools/mingw1510_64/bin"
bootstrap_qt="$bootstrap/6.12.1/mingw_64"
jobs=${QTSCROBBLER_JOBS:-4}

if [[ "$prefix/" == "$work/"* || "$work/" == "$prefix/"* ]]; then
    echo "Use separate directories for the patched Qt installation and build" >&2
    exit 2
fi
for path in "$prefix" "$work"; do
    if [[ -e "$path" || -L "$path" ]]; then
        echo "Patched Qt installation requires a fresh path: $path" >&2
        exit 1
    fi
done
for tool in cmake ninja curl tar git sha256sum; do
    if ! command -v "$tool" >/dev/null; then
        echo "Patched Qt installation requires $tool" >&2
        exit 1
    fi
done
for artifact in "$mingw/gcc.exe" "$mingw/g++.exe" "$bootstrap_qt/bin/lrelease.exe" \
                "$bootstrap_qt/bin/Qt6Gui.dll" "$bootstrap_qt/bin/Qt6Network.dll"; do
    if [[ ! -s "$artifact" ]]; then
        echo "The checksum-qualified Qt bootstrap is missing $artifact" >&2
        exit 1
    fi
done
export PATH="$mingw:$PATH"
test "$("$mingw/g++.exe" -dumpfullversion | tr -d '\r')" = 15.1.0

# Run from the source root. Inside another Git work tree, "git apply" skips every path
# and still succeeds, so stop repository discovery and prove that the source changed.
# Git for Windows compares long drive-letter paths, not the /c/... form of Git Bash.
apply_production_patch() {
    local patch=$1 changes
    GIT_CEILING_DIRECTORIES=$(cygpath -aml "$(cd .. && pwd -P)")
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

mkdir -p "$work"
work=$(realpath "$work")
source_archive=qtbase-everywhere-src-6.12.1.tar.xz
source_name=${source_archive%.tar.xz}
archive_base=https://download.qt.io/official_releases/qt/6.12
font_patch=CVE-2026-124650-qtbase-6.12.diff
network_patch=CVE-2026-134946-qtbase-6.12-0002.diff
source_url="$archive_base/6.12.1/submodules/$source_archive"
(
    cd "$work"
    curl --fail --silent --show-error --location --retry 3 --max-time 300 "$source_url" -o "$source_archive"
    curl --fail --silent --show-error --location --retry 3 --max-time 60 "$archive_base/$font_patch" -o "$font_patch"
    curl --fail --silent --show-error --location --retry 3 --max-time 60 "$archive_base/$network_patch" -o "$network_patch"
    {
        printf 'cd837bb9fd631e20439a04eaa0c2f252f19ad92fdf5adf10229d0fbc2fab2d53  %s\n' "$source_archive"
        printf '812f1e21def071abf5289fb6a117c055bafcbece00c1b7a16426d5a32cae1e40  %s\n' "$font_patch"
        printf 'a15984e72363a52334c0c15965e61dc7bc1c33e53a752b2365cdef247b62caf8  %s\n' "$network_patch"
    } > sources.sha256
    sha256sum --strict -c sources.sha256
    tar -xf "$source_archive"
    cd "$source_name"
    # Apply the production changes only. Advisory test fixtures are outside the SDK.
    for patch in "$font_patch" "$network_patch"; do
        apply_production_patch "../$patch"
    done
)

source_win=$(cygpath -am "$work/$source_name")
build_win=$(cygpath -am "$work/build")
prefix_win=$(cygpath -am "$prefix")
cc_win=$(cygpath -am "$mingw/gcc.exe")
cxx_win=$(cygpath -am "$mingw/g++.exe")
MSYS2_ARG_CONV_EXCL='*' cmake -S "$source_win" -B "$build_win" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix_win" \
    -DCMAKE_C_COMPILER="$cc_win" -DCMAKE_CXX_COMPILER="$cxx_win" \
    -DBUILD_SHARED_LIBS=ON -DQT_BUILD_EXAMPLES=OFF -DQT_BUILD_TESTS=OFF \
    -DFEATURE_freetype=ON -DFEATURE_system_freetype=OFF \
    -DFEATURE_harfbuzz=ON -DFEATURE_system_harfbuzz=OFF \
    -DFEATURE_system_jpeg=OFF -DFEATURE_system_png=OFF -DFEATURE_system_pcre2=OFF -DFEATURE_system_zlib=OFF \
    -DINPUT_openssl=no -DFEATURE_schannel=ON \
    -DFEATURE_sql_sqlite=ON -DFEATURE_system_sqlite=OFF \
    -DFEATURE_sql_db2=OFF -DFEATURE_sql_ibase=OFF -DFEATURE_sql_mimer=OFF \
    -DFEATURE_sql_mysql=OFF -DFEATURE_sql_oci=OFF -DFEATURE_sql_odbc=OFF -DFEATURE_sql_psql=OFF
MSYS2_ARG_CONV_EXCL='*' cmake --build "$build_win" --parallel "$jobs"
MSYS2_ARG_CONV_EXCL='*' cmake --install "$build_win"

# lrelease is a build-only QtTools executable from the same Qt release. Run it
# with the rebuilt Core DLL. No QtBase DLLs or plugins come from the bootstrap.
cp "$bootstrap_qt/bin/lrelease.exe" "$prefix/bin/"
cp -R "$work/$source_name/LICENSES" "$prefix/qt-licenses"
for runtime in libgcc_s_seh-1.dll libstdc++-6.dll libwinpthread-1.dll; do
    cp "$mingw/$runtime" "$prefix/bin/"
done
printf '[Paths]\nPrefix=..\n' > "$prefix/bin/qt.conf"
export PATH="$prefix/bin:$PATH"
test "$("$prefix/bin/qmake.exe" -query QT_VERSION | tr -d '\r')" = 6.12.1
"$prefix/bin/lrelease.exe" -version 2>&1 | grep -F '6.12.1'
test -s "$prefix/bin/windeployqt.exe"
test -s "$prefix/lib/cmake/Qt6Test/Qt6TestConfig.cmake"
test "$(printf '%s\n' "$prefix"/plugins/sqldrivers/*.dll)" = "$prefix/plugins/sqldrivers/qsqlite.dll"
for runtime in Qt6Gui.dll Qt6Network.dll; do
    if cmp -s "$prefix/bin/$runtime" "$bootstrap_qt/bin/$runtime"; then
        echo "$runtime unexpectedly matches the unpatched SDK" >&2
        exit 1
    fi
done

(
    cd "$prefix"
    sha256sum bin/Qt6Core.dll bin/Qt6Gui.dll bin/Qt6Network.dll \
        plugins/platforms/qwindows.dll plugins/sqldrivers/qsqlite.dll \
        plugins/tls/qschannelbackend.dll > qt-patched-runtime.sha256
    {
        printf 'Sources:\n%s\n%s\n%s\n' "$source_url" "$archive_base/$font_patch" "$archive_base/$network_patch"
        cat "$work/sources.sha256"
        "$mingw/g++.exe" --version
        printf '\nInstalled runtime:\n'
        cat qt-patched-runtime.sha256
    } > qt-patch-provenance.txt
    sha256sum --strict -c qt-patched-runtime.sha256
)
