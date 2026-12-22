# Windows FSRS training helper

This CLI reads a single JSON request from standard input and returns one JSON result. It never opens the user's collection. VocabApp sends numeric review sequences and optional model weights, then decides when to save or activate the result.

## Build and test

From the repository root in PowerShell, use a Windows x64 Rust toolchain. A normal Cargo installation with its matching linker works. The existing workstation build also supports a private GNU toolchain under `.build/fsrs-rust` with MSYS2 MinGW-w64 binutils, including `dlltool` and `as`.

```powershell
.\tools\fsrs_fit\build.ps1
.venv\Scripts\python.exe -B tools\fsrs_fit\test_cli.py
```

Use `-Offline` on the build script when the locked crates are cached. The resulting `.build/fsrs-fit-target/release/fsrs_fit.exe` has no runtime Rust installation requirement. The test can also take the full path of an already bundled helper. Refresh `THIRD_PARTY.txt` if changing any locked dependencies.

## Protocol

Each item contains one card's entire history up to a scored recall. A review is a pair of the FSRS rating (1–4) and elapsed study days. The first delay is zero. Intermediate same-day reviews are retained. The final review has a positive delay. The caller sends items in chronological order and assigns the same integer ID to each prefix from the same card. Use a maximum of 256 reviews per item.

```json
{"items":[[[3,0],[3,0],[1,1]],[[3,0],[3,0],[1,1],[3,2]]],"card_ids":[1,1],"parameters":null}
```

When available, `parameters` holds the previous 21 weights. Results include `engine`, `status`, `samples` after outlier filtering, `parameters`, `default_loss`, `before_loss` and `after_loss`. Only `optimized` includes candidate weights. The statuses `insufficient` and `initial_only` skip training, and `no_gain` means the candidate did not beat both the current and default models. Invalid requests return `error` with exit code 2.

The helper calls [fsrs-rs 6.6.2](https://github.com/open-spaced-repetition/fsrs-rs/blob/v6.6.2/src/training.rs) with [Anki's preset training settings](https://github.com/ankitects/anki/blob/3bd44804/rslib/src/scheduler/fsrs/params.rs). It uses eight epochs, short-term learning and one relearning step. The comparison uses recency-weighted log loss on the submitted histories with `evaluate_with_card_ids`. It measures historical fit. Testing future recall would require separate observations.
