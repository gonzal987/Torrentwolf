# Torrentwolf

🇪🇸 [Versión en español](README.es.md)

A fast torrent client with a **built-in antivirus**, a link capturer ("JDownloader-style"), a **YouTube → MP4 / MP3** downloader, an **eD2K / Kad** (eMule) section with search, and a movie index. Black-and-green rounded interface with light and dark modes, available in several languages.

| YouTube · MP4 / MP3 | eMule · eD2K and Kad | Antivirus |
|---|---|---|
| ![YouTube](docs/screenshots/youtube.png) | ![eMule](docs/screenshots/emule.png) | ![Antivirus](docs/screenshots/antivirus.png) |

## Features

- **Torrents** – magnet links and `.torrent` files, tuned for speed: no limits by default, up to 1500 connections, DHT, LSD, UPnP/NAT-PMP, uTP and extra public trackers.
- **Built-in antivirus** – every file is scanned as soon as it finishes downloading. If something is found, the download pauses and an alert offers exactly three choices:
  *Put in quarantine* · *Allow the download* · *Delete the malicious file and stop the download*.
  Detection: known signatures (EICAR + your own SHA-256 list), Microsoft Defender (Windows), disguised executables (an `.exe` named `.mp4`), double extensions and executables hidden inside downloads.
- **Link capturer** – copy any direct download link and Torrentwolf offers to download it in several segments at once, with pause/resume and antivirus. It does **not** bypass captchas or wait timers: for such pages it asks you to open the page and copy the direct link.
- **YouTube (MP4 / MP3)** – paste a video link, pick **MP4** (Best, 1080p, 720p, 480p, 360p) or **MP3** (320/192/128 kbps) and press *Download*. Progress bar, pause/resume, several videos in a queue, antivirus scan at the end (same 3-option alert). Powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp); `ffmpeg` comes with the Python package `imageio-ffmpeg`, and a portable JavaScript engine (Deno) is downloaded by itself on first use if your PC has none. Single videos only (no playlists). If YouTube changes something and downloads start failing, press *Update engine* and restart.
- **eMule (eD2K and Kad)** – paste `ed2k://` links or search both networks from the search bar. Nothing to install: Torrentwolf downloads the official portable **aMule** the first time, runs it in the background (no window), downloads the server list and Kad nodes, and connects by itself.
- **Movies (index only)** – browse new releases, popular and top-rated movies with cover, release date, IMDb rating and synopsis, plus a search bar. It is a catalog only: it has no download buttons. Data comes from Wikidata/Wikipedia and the public IMDb datasets (no API key needed; an optional free TMDb key improves covers).
- **Quarantine, Settings, languages** – restore or delete isolated files; dark/light theme; download folder, speed, connections, ports; language selector (English and Spanish included, easy to add more).

## Requirements

- Windows 10/11 (Linux and macOS should work for the torrent/link parts; the antivirus' Defender support and the portable aMule download are Windows-only).
- **Python 3.10 – 3.13** (libtorrent has no wheels for Python 3.14+ yet). Get it at <https://www.python.org/downloads/> and tick *"Add Python to PATH"*.

## Quick start (Windows)

1. Download or clone this repository.
2. Double-click **`iniciar.bat`**. The first run installs the dependencies (`libtorrent`, `customtkinter`, `pillow`, `yt-dlp`, `imageio-ffmpeg`) and starts the program. If something fails, the error is saved in `instalacion.log`.

Manual start on any OS:

```bash
pip install -r requirements.txt
python main.py
```

## Using it

- **Torrents** → *Magnet link* or *.torrent file*.
- **YouTube** → paste a video link (or copy it before opening the section: it is filled in for you), choose MP4/MP3 and quality, *Download*. Files go to `Descargas\YouTube` unless you press *Change*.
- **Links** → copy a link (the clipboard watcher offers to download it) or use *Paste links*.
- **eMule** → use the search bar (choose eD2K or Kad), or paste an `ed2k://|file|…` link. For the best speed, open **TCP 4662** and **UDP 4672** on your router (High ID). eMule only downloads while Torrentwolf is open.
- **Antivirus** → *Test the alert* creates the harmless EICAR test file so you can see the 3-option alert.
- **Settings → Appearance and language** → theme and language.

## Languages

English and Spanish are included. Adding a language only takes a JSON file – see [TRANSLATING.md](TRANSLATING.md).

## Tests

All tests run offline (they use local servers). From the project folder:

```bash
python tests/test_motor.py        # torrents + antivirus (local seeder)
python tests/test_enlaces.py      # direct links
python tests/test_peliculas.py    # movie index (fake TMDb/Wikidata server)
python tests/test_idiomas.py      # translations
```

Tests whose names start with `test_ui_` need a display (on Linux: `xvfb-run`). `test_emule.py` and `test_ui_emule.py` need `amuled` installed (Linux: `apt install amule-daemon`). Set `TORRENTWOLF_PRUEBAS=1` so the tests do not start aMule by themselves, and `TORRENTWOLF_IDIOMA=es` to run the UI tests in Spanish.

## Project layout

```
main.py                 entry point
iniciar.bat             Windows launcher (picks Python 3.10–3.13, installs dependencies)
torrentwolf/
  engine.py             libtorrent session, settings, quarantine actions
  antivirus.py          scanners and heuristics
  enlaces.py            segmented HTTP downloads
  youtube.py            YouTube MP4/MP3 downloads (yt-dlp + ffmpeg)
  emule.py, amule_ec.py, amule_portatil.py   aMule control (EC protocol) + portable aMule
  peliculas.py          movie index (Wikidata / TMDb / IMDb datasets)
  i18n.py               translation system
  ui*.py                customtkinter interface
idiomas/                language files (en.json, …)
tests/                  automatic tests
docs/screenshots/       images used in this README
```

## Legal notice

Torrentwolf is a download client: it only downloads what **you** point it to. You are responsible for respecting copyright and the laws of your country. The *YouTube* section is meant for videos that are yours, in the public domain, under a Creative Commons license, or that you have permission to save: YouTube's Terms of Service do not allow downloading videos without authorization. It does not bypass DRM or log in to any account. The project does not include, index or link to catalogs of copyrighted content. The *Movies* section only shows public metadata (titles, covers, ratings) and offers no downloads.

## Credits and licenses

- Code: [MIT License](LICENSE).
- [libtorrent](https://libtorrent.org/) (BSD), [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) (MIT), [Pillow](https://python-pillow.org/) (HPND), [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense) and [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) (BSD-2; it ships an [FFmpeg](https://ffmpeg.org/) build, LGPL/GPL).
- [aMule](https://www.amule.org/) (GPL) is **not bundled**: the program downloads the official portable build from its project page on first use.
- Movie data: [Wikidata](https://www.wikidata.org/) (CC0), [Wikipedia](https://www.wikipedia.org/) summaries (CC BY-SA), covers from Wikimedia Commons (each file has its own license), and the [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/) (personal, non-commercial use). IMDb is a trademark of its owner; this project is not affiliated with IMDb, TMDb, Wikimedia or the aMule project.
