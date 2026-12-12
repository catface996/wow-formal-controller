# Known test failures (2026-12-12, Linux host)

Logged at the commander's request (msg_734313942659), to fix later. None of these failures comes from today's
changes. All were seen on the Linux host (Python 3.9) with the machine-specific overlays in place.

## collector (9 of 328)

Run with `python3 -m unittest discover -s collector/tests -t .`

| Test | Symptom | Likely cause |
|---|---|---|
| test_runner.Backoff.test_every_record_publishes_the_backoff_while_it_lasts | `status_s` 2 != 1 | The tests read the live config, so `collector/config.local.json` leaks in. Tests should load `config.json` only, or patch the loader. |
| test_runner.Backoff.test_nothing_is_held_while_somebody_fights | 2 != 1 | Same overlay leak (`status_s`). |
| test_runner.Backoff.test_the_configured_period_is_kept_also_a_slower_one | (2,2,2,3.0) != (5,5,5,7.5) | Same overlay leak. |
| test_runner.Backoff.test_the_loop_keeps_the_configured_period | [2.0]*3 != [1.0]*3 | Same overlay leak. |
| test_runner.Backoff.test_the_minute_summary_says_so | 2 != 1 | Same overlay leak. |
| test_runner.Backoff.test_too_many_open_files_holds_the_extra_reads_for_60_s_the_looks_and_the_period_stay | (2, …) != (1, …) | Same overlay leak. |
| test_runner.Round.test_status_every_status_s | ['wow_owenzb','wow_owenzc'] != [] | Overlay leak (`status_s`) plus the test's server names. |
| test_mcp.Reconnect.test_a_kept_connection_that_answers_nothing_is_counted_with_its_idle_time | ERROR | Local fake MCP server socket timing on Linux. |
| test_mcp.Timeouts.test_the_per_call_timeout_applies_to_the_kept_socket | ERROR | Same as above. |

## lootplus (2, only while `lootplus/config.local.json` exists)

`test_small10.Config.test_auto_retry_after_yield` and `test_small10.Config.test_the_package_file_leaves_them_off`
read the config with the local overlay. Since 15:31 the overlay turns on y3_end_still, y3_regroup and
auto_retry_after_yield (commander approved, plan A). Both pass when the overlay file is absent.

Do not move the overlay aside to run them while loot+ is live. loot+ hot-reloads its config, so moving the file
switched it to dryrun with auto off for 13 s at 15:32.

## Other known failures

- decide: 1 failure (test_mcp_keepalive)
- heal-guard-app `node test/check.js`: 1 failure (quit timing)

## Suggested fix

Give `config.load()` an `overlay=False` switch, or point it at a temp path in tests, so the tests never read
`*.local.json`. The test_mcp timing failures need a separate look.

## common: an intermittent hang (seen 2026-12-12 17:55)

`common.tests.test_retreat.MainUnreadable` (test_a_round_without_the_main_writes_all_five_files) sometimes never
returns and spins one CPU. It happened in 1 of 6 runs of the old code too (stash), so it predates the
retreat_chase_hopeless change. Until it is fixed, run the suite with a timeout, e.g. `timeout 60 python3 -m unittest
discover -s common/tests -t .`.
