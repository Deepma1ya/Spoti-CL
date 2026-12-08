# Spoti-CL

**Spotify links in. High quality audio out.**

Spoti-CL turns a Spotify track, album, playlist or artist link into audio files
or a live stream you can pipe into a Discord voice channel. No Spotify client
id, no OAuth, no account, no ads.

```bash
spoti-cl get "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"
spoti-cl get "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M" -f mp3
spoti-cl stream "https://open.spotify.com/track/..." | ffplay -autoexit -nodisp -i pipe:0
```

## Start here

### 1. Install

GitHub shows a **copy button** at the top-right of each command block.

**Windows — install or update:**

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Deepma1ya/Spoti-CL/main/install.ps1 | iex"
```

The command finds a usable Python, clones the repo, creates a virtual
environment, installs Spoti-CL, puts `spoti-cl` and `spotidl` on your PATH, and
verifies the result. No admin rights and no Python install needed.

**Windows — uninstall:**

```powershell
powershell -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/Deepma1ya/Spoti-CL/main/uninstall.ps1 | iex"
```

It removes the commands, virtual environment, cache, history, PATH entry and
`%LOCALAPPDATA%\spoti-cl`. Your downloaded music is left alone.

Prefer buttons? Download `install.bat` or `uninstall.bat` and double-click it.
On macOS/Linux, use [pipx](https://pipx.pypa.io):

```bash
pipx install spoti-cl     # install
pipx uninstall spoti-cl  # remove
```

`ffmpeg` is only needed for mp3/flac and for streaming. Install it with
`winget install Gyan.FFmpeg`, `brew install ffmpeg` or `apt install ffmpeg`.

### 2. Open a new terminal

```bash
spoti-cl
```

That opens the interactive shell. Paste a Spotify link and press enter — the
download starts. Files land in `downloads/spoti-cl/` by default.

### 3. Or use it as a command

```bash
spoti-cl info <link>              # metadata, add --json for machine output
spoti-cl get <link>               # download
spoti-cl stream <link>            # raw audio bytes on stdout
spoti-cl serve                    # HTTP service for bots
spoti-cl search "<query>"         # Spotify catalogue search
spoti-cl doctor                   # check the environment
spoti-cl config --set format=mp3  # change a default
```

---

## Desktop app (Rust)

A separate minimal GUI lives in `desktop/`. It calls the same `spoti-cl get`
command, so downloads behave exactly like the CLI. Paste a link, pick a format,
set the output folder and press Download.

```bash
cd desktop
cargo build --release
cargo run --release
```

See `desktop/README.md` for details and `desktop/design-system/` for the
UI Pro Max design system used by the app.

---

## Interactive shell

Run `spoti-cl` with no arguments (or `spoti-cl shell`) and one warm session
stays alive: the anonymous token and the metadata/match caches remain hot, so
later commands are faster.

```console
                    /update to install v0.2.0
        ↓ DOWNLOAD  ·  grab audio for a link   ⠋  01/08  ●○○○○○○○  fmt:best

  ▌
  ▌  Paste a Spotify link, press enter to download...
  ▌
  ▌
  ~  downloads/spoti-cl   tab next  ·  s-tab back  ·  enter run  ·  ctrl+p cmds
```

### Modes

Press `tab` to cycle modes; each mode owns one job and runs when you press
enter. `shift+tab` walks backwards. `up`/`down` recalls earlier input. Typing
a command name such as `info <link>` still works in any mode.

| Mode | What it does |
| --- | --- |
| `DOWNLOAD` | download a track, album, playlist or artist |
| `INSPECT` | print metadata and the first tracks of a link |
| `SEARCH` | search tracks; type `pl <name>` to search playlists |
| `PLAY` | stream a link through `ffplay` |
| `FILES` | press enter to list the folder, or type a folder to enter it |
| `SERVE` | press enter to start the HTTP service for bots |
| `DOCTOR` | press enter to check the environment |
| `CONFIG` | press enter to view defaults, or type `key=value` to change one |

### Ctrl+P command palette

A centred, searchable panel like OpenCode's. Type to filter, `up`/`down` to
move, `enter` to run, `esc` to close. Sections cover suggested commands, all
eight modes, every download format, cookie sources and system actions.

`ctrl+l` repaints the landing view, `ctrl+d` leaves, and `help` prints the full
mode and command list.

The wordmark is the ANSI block art in two tones — muted grey on the left,
bright white on the right. Each mode has its own accent colour; the rail
recolours with the mode, the pulse animates while idle, and a `»` flashes on a
mode switch. The whole landing stack centres on the live console width, so it
stays centred when the window is resized. Below 80 columns or 22 rows the
shell prints `Window too small....` instead of a cramped layout.

### Keyboard shortcuts

| Key | Action |
| --- | --- |
| `tab` / `shift+tab` | next / previous mode |
| `enter` | run the current mode |
| `up` / `down` | recall earlier input |
| `ctrl+p` | open the command palette |
| `ctrl+l` | repaint the landing view |
| `ctrl+c` | interrupt the current command |
| `ctrl+d` | leave the shell |

---

## Downloading

Files are named `Artist - Title.ext`, tagged with title, artist, album, track
number and year, and carry cover art. Playlists are paged through completely:
a 216-track playlist is fetched in three pages and downloaded in full.

```bash
# best quality, source container untouched (no re-encode)
spoti-cl get "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"

# 320 kbps mp3, six workers, first 20 tracks of a playlist
spoti-cl get "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M" \
  -o music -f mp3 -q 320 -t 6 -n 20

# lossless container for archiving
spoti-cl get "https://open.spotify.com/album/5Z9iiGl2FcIfa3BMiv6OIw" -f flac

# cross reference MusicBrainz and stamp the ISRC into tags (slower, cached)
spoti-cl get "https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b" --isrc
```

| Format | Behaviour |
| --- | --- |
| `best` | keeps the source container (`m4a`, `webm`, `opus`), no re-encode |
| `mp3` | ffmpeg transcode, 320 kbps by default (`-q`) |
| `flac` | lossless container via ffmpeg |
| `opus`, `m4a`, `aac`, `wav` | ffmpeg transcode |

Useful flags: `-o/--output`, `-f/--format`, `-q/--quality`, `-t/--threads`,
`-n/--limit`, `--overwrite`, `--no-cover`, `--no-tags`, `--isrc`.

### Preferred format

Pick a format in the Ctrl+P palette, in `CONFIG` mode, with
`spoti-cl config --set format=mp3`, or with `SPOTICL_FORMAT=flac`. The choice
is saved and shown as `fmt:<name>` in the mode strip. A per-command `-f` flag
always wins.

### YouTube sign-in checks

If YouTube answers `Sign in to confirm you're not a bot`, Spoti-CL retries the
track with cookies from a browser already signed in on the machine. Detection
order: Edge, Chrome, Brave, Chromium, Firefox, Opera, Vivaldi. Ordinary errors
are not retried.

Pin a browser in the palette's `Cookie source` section, or use:

```bash
spoti-cl config --set cookie_browser=edge
```

`SPOTICL_COOKIE_BROWSER=firefox` does the same for one run. Set it to `none`
to disable the retry. An exported Netscape cookie file via `cookie_file` still
takes priority.

---

## For Discord bots and other programs

Run the local HTTP service:

```bash
spoti-cl serve --host 127.0.0.1 --port 8765
```

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | liveness probe |
| `GET /resolve?url=<link>` | JSON manifest of a track, album or playlist |
| `GET /search?q=<query>&limit=10` | JSON list of tracks |
| `GET /search?q=<query>&type=playlist` | JSON list of playlists |
| `GET /audio?url=<link>` | streamed audio, `Range` aware |

`/audio` returns metadata in headers: `X-Spotify-Id`, `X-Spotify-Title`,
`X-Spotify-Artist`, `X-Spotify-Album`, `X-Spotify-Duration`, `X-Spotify-Cover`,
`X-Spotify-Url`, `X-Match-Id`, `X-Match-Score`.

A complete `discord.py` example lives in `examples/discord_bot.py`. Discord
voice wants 48 kHz stereo s16le, so the direct media URL is handed to ffmpeg
and ffmpeg's output is handed to Discord.

---

## Python API

```python
from spoti_cl import SpotiCL

app = SpotiCL()

tracks = app.tracks("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")
match = app.match(tracks[0])            # best source plus score
info = app.stream_info(tracks[0].url)   # direct media URL

for chunk in app.stream(tracks[0].url):  # raw audio bytes
    ...

app.download("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "music")
```

---

## How it works without a Spotify client id

Spoti-CL uses the same anonymous surfaces as the Spotify web and embed
players:

| Need | How it is satisfied |
| --- | --- |
| Session token | the embed page hands out an anonymous bearer token, read from `__NEXT_DATA__` |
| Track metadata | the PathFinder GraphQL gateway serves complete tracks, albums and playlists |
| ISRC | Spotify's track endpoints throttle anonymous callers, so MusicBrainz cross-references the recording |
| Search | the anonymous `/v1/search` endpoint |
| Query hashes | persisted-query SHA-256 hashes are parsed from the public web player bundle at runtime and cached, so an upstream rotation does not break the tool |
| Audio | YouTube via `yt-dlp`; ffmpeg only when a transcode is requested |

Spotify metadata never requires a login. Browser cookies are used only for the
optional YouTube bot-check retry described above.

Playlists and albums are paged through, and matches are cached for 30 days
(canonical metadata for 180 days), so a large playlist pays the search cost
once.

---

## Configuration

`spoti-cl config` prints the settings; `spoti-cl config --set k=v` changes
them. The file is `%APPDATA%\spoti-cl\config.json` on Windows or
`~/.config/spoti-cl/config.json` on macOS/Linux.

| Key | Default | Meaning |
| --- | --- | --- |
| `format` | `best` | default output format |
| `quality` | `320` | bitrate for lossy formats |
| `threads` | `4` | parallel downloads |
| `output` | `downloads/spoti-cl` | default output directory |
| `embed_cover` | `true` | embed cover art |
| `embed_metadata` | `true` | write tags |
| `lyrics` | `false` | write lyrics when available |
| `min_score` | `0.62` | acceptance threshold for a match |
| `search_results` | `8` | candidates fetched per query |
| `match_timeout` | `25` | yt-dlp socket timeout |
| `cookie_file` | empty | Netscape cookie file for yt-dlp |
| `cookie_browser` | `auto` | browser for bot-check retry, or `none` |
| `proxy` | empty | proxy URL passed to yt-dlp |
| `prefer_original` | `true` | prefer original recordings during matching |
| `user_agent` | Chrome UA | user agent used for anonymous requests |

Environment overrides: `SPOTICL_FORMAT`, `SPOTICL_QUALITY`,
`SPOTICL_THREADS`, `SPOTICL_OUTPUT`, `SPOTICL_PROXY`, `SPOTICL_COOKIES`,
`SPOTICL_COOKIE_BROWSER`, `SPOTICL_MIN_SCORE`, `SPOTICL_CACHE_DIR`,
`SPOTICL_CONFIG`.

---

## Layout

```text
src/spoti_cl/
  cli.py            argparse front end
  tui.py            interactive shell, palette, banner and repaint
  api.py            public facade (SpotiCL)
  urls.py           link and URI parsing
  models.py         Track / Collection / Match / Candidate
  textutil.py       normalisation used by the matcher
  cache.py          JSON cache with TTL
  config.py         defaults, config file, env overrides
  modes.py          Tab-cycled modes
  formats.py        download format list and labels
  cookies.py        browser detection and bot-check handling
  server.py         HTTP service for bots
  spotify/
    session.py      anonymous token and runtime hash discovery
    client.py       PathFinder and Web API calls
    resolve.py      payloads -> models
  match/
    canonical.py    ISRC cross reference (MusicBrainz)
    candidates.py   yt-dlp search
    score.py        candidate scoring
    engine.py       query ladder and caching
  audio/
    download.py     yt-dlp download, naming, batching, cookie retry
    tags.py         metadata and cover art (mutagen)
    stream.py       direct media URL and byte streaming
examples/discord_bot.py
tests/
```

---

## Notes and limits

- Metadata comes from Spotify; audio comes from YouTube. The encrypted Spotify
  audio stream is never touched.
- `best` means the highest bitrate the source offers. YouTube caps most music
  uploads around 130–160 kbps, so `-f flac` gives a lossless *container*, not
  lossless source audio.
- Spotify throttles bursts of anonymous reads. Spoti-CL keeps request counts
  low with cached tokens/metadata and full pagination.
- Podcasts and audiobook episodes resolve as metadata, but matching targets
  music recordings.
- Nothing here is affiliated with Spotify. Use it with material you have the
  right to use.

## Credits

The PathFinder persisted-query technique came from reading public community
implementations of the Spotify web client, notably
[SpotAPI](https://github.com/Aran404/SpotAPI) and
[spotifly](https://github.com/tr1ckydev/spotifly). The matching heuristics and
everything else in this repository are original.

MIT licensed.
