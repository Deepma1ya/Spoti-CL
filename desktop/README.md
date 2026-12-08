# Spoti-CL Desktop

A minimal Rust desktop front end for Spoti-CL. It uses the same engine as the
CLI — every download runs `spoti-cl get` under the hood, so metadata, matching,
formats and the browser-cookie retry are identical.

## Build and run

Requires Rust 1.85+ and the installed Spoti-CL command.

```bash
cd desktop
cargo build --release
cargo run --release
```

The shipped Windows executable is `desktop/publish/spoti-cl-desktop.exe`. To
rebuild it after changing the Rust source, run `build-publish.ps1`; it compiles
a release binary and copies it into `publish/`.

## What it does

- paste a Spotify track, album, playlist or artist link
- choose `best`, `mp3`, `flac`, `opus`, `m4a`, `aac` or `wav`
- set the output folder (default `downloads/spoti-cl`)
- press **Download** and watch the last lines of the CLI output
- press **Open folder** to reveal the downloads in Explorer/Finder

## Design

The visual system is in `design-system/spoti-cl-desktop/MASTER.md`: Minimalism
& Swiss Style, one green accent on a dark monochrome palette, generous spacing
and no gradients. The window is resizable; the content column stays centred.

The app was built with [iced](https://iced.rs) 0.14 using the Elm-style
`application(new, update, view)` structure. No web view is involved.
