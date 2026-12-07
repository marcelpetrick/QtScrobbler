# GitHub About

## Published description

Qt 6.12 desktop app and CLI that imports listening histories from iPods, MTP players and Audioscrobbler logs, lets you review and edit the tracks, and scrobbles them to Last.fm or Libre.fm. Linux AppImage and Windows ZIP; 99% line coverage and mutation-tested. Fork of the original SourceForge QTScrobbler.

## Alternative descriptions

**Short.** Scrobble portable-player listening history from a Linux desktop app or CLI with this independent fork of the original SourceForge QTScrobbler, ported to Qt 5 and then Qt 6.12.

**Technical.** This independent GPLv2 fork of the original SourceForge QTScrobbler was ported to Qt 5 and then Qt 6.12 and is maintained on Linux, with GUI and CLI tools for importing log, iPod, and MTP listening histories.

## Ten discovery topics

`scrobbler`, `audioscrobbler`, `lastfm`, `librefm`, `ipod`, `mtp`,
`linux`, `qt6`, `cplusplus`, `mutation-testing`.

Swap candidates include `qt`, `cmake`, `music`, and `desktop-application`.
The topics identify the product, its ecosystem, and the native mutation tests.

## Evidence

| Claim | Repository evidence |
| --- | --- |
| Original SourceForge fork and Qt ports | [Original project](https://qtscrob.sourceforge.net/), import commit `919faaf`, Qt 5 port commit `9286e99`, [changelog](CHANGELOG) |
| Qt 6.12 and maintained Linux build | [CMake configuration](../CMakeLists.txt), [dependency qualification](DEPENDENCIES.md), [README](../README.md) |
| Desktop and CLI | [GUI implementation](../src/qt/src/qtscrob.cpp), [CLI implementation](../src/cli/app.cpp) |
| Track review and submission | [GUI tests](../tests/test_gui.cpp), [submission contracts](../tests/test_submit.cpp) |
| Log / iPod / MTP import | [parsers](../src/lib/CMakeLists.txt), [architecture](ARCHITECTURE.md) |
| Linux and Windows release assets | [GitHub releases](https://github.com/marcelpetrick/QtScrobbler/releases), [CI and release checks](GITHUB_ACTIONS.md) |
| GPLv2 | [license](../LICENSE) |
| Native tests, 99% line coverage, and mutation testing | [measured quality results](QUALITY.md#measured-results), [mutation qualification](MUTATION_TESTING.md) |

The GitHub API confirmed the description and all ten topics on 2026-12-06.
