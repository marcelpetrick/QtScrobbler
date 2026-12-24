# Acceptance and end-to-end checks

The acceptance suite exercises the real production targets with temporary settings,
fixture copies, Qt event loops and bounded loopback HTTP servers. Default tests use
fictional credentials and simulated services/devices.

## Workflow coverage

| Workflow | Test and exact acceptance evidence | Scope |
| --- | --- | --- |
| CLI import and upload | [upload](../tests/test_cli.cpp): launches scrobbler, asserts exact handshake/POST fields, source-version header, timestamp, normal exit and removal of the copied source log | Process end-to-end with a loopback service |
| CLI failure and metadata lookup | [CLI contracts](../tests/test_cli.cpp): argument/config/parser errors, rejected upload, missing-duration resolution before submission, retained source and exit codes | Process end-to-end; no live service |
| GUI import, edit and close | [importEditAndClose](../tests/test_gui.cpp): real production window, exact table fields, edits propagated into tracks, settings reopened, safe source clear and close | Qt widget acceptance inside Qt Test |
| Libre.fm handshake | [proxy regression](../tests/test_submit.cpp) verifies that the built-in site connects to `libre.fm:443` and a Custom route using the same host keeps HTTP | Offline transport check |
| GUI submit and cancel | [submissionProgress](../tests/test_gui.cpp): actual Submit/Cancel button clicks, progress lifetime, disabled/enabled actions, outcome signal and exact source/track retention for success/failure/cancel | Qt widget and network integration |
| GUI startup and shutdown | [private-display process test](../tests/test_gui_process.py): launches actual qtscrob under Xvfb, finds its real window, requests WM_DELETE_WINDOW and verifies graceful exit | Display-backed process end-to-end smoke |
| Retry without duplicate submission | [Scrobble contracts](../tests/test_scrobble.cpp): failed/auth/cancel retry clears only after success, successful sites receive no duplicate request, replacement imports preserve prior source | Production controller acceptance with loopback HTTP |
| Translation loading | [catalog contracts](../tests/test_translations.cpp): actual QTranslator resources, every active catalog entry and placeholders | Runtime resource integration |
| Extracted package | [package checker](../tools/run_quality_checks.py): archive extraction, ldd, exact CLI/GUI versions and observed real GUI startup | Packaged entry-point smoke; host Qt runtime required |

The GUI workflow suite runs the real widgets and controller in the test process.
The standalone GUI process check covers startup and shutdown. Physical MTP and
iPod testing and authenticated live submissions remain open; see the
[manual owner checks](#manual-owner-checks). The Libre.fm
investigation used credential-free requests to check endpoint reachability.

## Run the checks

On Linux, build with the selected Qt and zlib prefixes, then run:

```sh
python3 tools/run_offline.py -- ctest --test-dir build --label-regex acceptance --output-on-failure --no-tests=error
python3 tools/run_offline.py -- ctest --test-dir build --label-regex e2e --output-on-failure --no-tests=error
python3 tools/run_offline.py -- python3 tools/run_quality_checks.py --stage package \
  --build-dir build --report-dir /path/to/new-package-reports
```

Labels organize existing deterministic checks; they do not replace the complete
pipeline, source line/branch thresholds, sanitizers, or native mutation qualification.
See [quality results](QUALITY.md#measured-results) and the [execution plan](plan.md)
for exact versions, observed results and unresolved release requirements.

## Manual owner checks

These optional checks need the owner's own Last.fm account and devices. Do them by
hand. Never add them to CTest, the pipeline or a workflow, and never store credentials
in the repository, a report or a log. Start the programs directly, because
`tools/run_offline.py` blocks external access.

### Live Last.fm submission

This check submits one track to the real profile. Use a track you really played, or
an invented one that you delete from the profile afterwards. Do not use
`examples/scrobble.log`; it must not go to a real service.

1. Create a private directory with separate settings and a one-track log. Replace the
   artist, album and title. The last two values are the duration in seconds (at least
   30) and the start time, here ten minutes ago.

   ```sh
   live_dir=$(mktemp -d)
   export XDG_CONFIG_HOME="$live_dir" XDG_CACHE_HOME="$live_dir"
   printf '#AUDIOSCROBBLER/1.1\n#TZ/UTC\n#CLIENT/manual-check\n' > "$live_dir/.scrobbler.log"
   printf '%s\t%s\t%s\t1\t%s\tL\t%s\t\n' 'Artist' 'Album' 'Title' 210 "$(($(date +%s) - 600))" \
     >> "$live_dir/.scrobbler.log"
   ./build/qtscrob -c "$live_dir/live.conf"
   ```

2. In the settings, enable only Last.fm, enter the account and save. `live.conf` then
   holds the user name and an MD5 hash of the password. Treat it like the password.
   The Last.fm handshake uses HTTP, so use a trusted network.
3. Open `$live_dir`, check the single row and press Submit. To check the CLI instead,
   close the GUI and run `./build/scrobbler -f -l "$live_dir" -c "$live_dir/live.conf"`.
4. Check that the program reports success, that `.scrobbler.log` is gone and that the
   profile shows the track once with the right time. After a failure the log must
   still be there.
5. Delete the settings with `rm -r "$live_dir"` and close the shell.

### Physical iPod or MTP player

A successful submission deletes the iPod's `Play Counts` file or resets the play
counts on the MTP player. Importing alone does not change them.

1. Connect only the player under test; the MTP import reads and clears every connected
   MTP device. Back up the player. For an iPod, copy `iPod_Control/iTunes` to the computer.
2. Start the GUI with a private directory as above, but without an account. Open the
   iPod directory or the MTP device and compare a few rows with the player: artist,
   title, duration and number of plays. Close the GUI without submitting.
3. Import again and check that the same rows appear.
4. Optional: test submission and clearing with a few real plays, following the live
   check above. Use a player that holds only those plays; one play older than 30 days
   stops the whole submission. MTP plays have no stored time, so the program counts
   their times back from now. Clearing affects all play
   counts on the player, even for rows you removed from the table. Afterwards check
   that the play counts are cleared and the music still plays.

### What to record

Add a dated entry to [plan.md](plan.md) with the application version and package, the
operating system, GUI or CLI, the service or the player model and firmware, the number
of tracks, the expected and actual result, and any error message. Leave out the user
name, the password hash, device serial numbers and verbose logs. Then update the
status in the [acceptance audit](ACCEPTANCE_AUDIT.md#open-owner-checks). A failed or
skipped check stays open.
