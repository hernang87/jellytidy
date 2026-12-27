# jellytidy

Two small command-line tools that get video files ready for [Jellyfin](https://jellyfin.org).

- **`jellytidy`** sorts finished downloads into your TV and movie libraries and fixes misleading tags.
- **`jellytidy-subs`** puts downloaded subtitles next to the right episode, timed to the actual audio.

```
Downloads/Complete/                       Media/
  The.Show.S01.1080p-GRP/                   Shows/The Show/Season 01/
    The.Show.S01E01.1080p-GRP.mkv    ->       The.Show.S01E01.1080p-GRP.mkv
    Subs/2_English.srt                        The.Show.S01E01.1080p-GRP.en.srt
  Some.Film.2021.1080p.mkv                  Movies/Some.Film.2021.1080p.mkv
```

## Install

You need macOS or Linux, Python 3.9 or newer, ffmpeg and lsof.
There are no Python packages to install.

- macOS: `brew install ffmpeg` (lsof is already there)
- Debian or Ubuntu: `sudo apt install ffmpeg lsof`

```
git clone https://github.com/hernang87/jellytidy.git
cd jellytidy
mkdir -p ~/.local/bin ~/.config/jellytidy
ln -s "$PWD/jellytidy" "$PWD/jellytidy-subs" ~/.local/bin/
cp -n config.example.ini ~/.config/jellytidy/config.ini
```

`~/.local/bin` must be on your `PATH`. Keep the cloned folder: the commands link to it.

## Settings

Edit `~/.config/jellytidy/config.ini`:

| Setting | Meaning |
|---|---|
| `downloads` | Folder to sort. Everything directly inside it is looked at. |
| `shows` | Your Jellyfin TV library. |
| `movies` | Your Jellyfin movie library. |
| `subtitle_zips` | Where you save subtitle zips. Only `jellytidy-subs` uses it. |
| `subtitle_language` | `en`, `es`, `pt`, `fr`, `it` or `de`. |

The folders must already exist. `shows` and `movies` must be separate, on the same disk as
`downloads`, and may be inside it. In Jellyfin, add `shows` as a library of type Shows and
`movies` as one of type Movies.

## Use

Try `--dry-run` first: it shows what would happen and changes nothing.

```
jellytidy --dry-run
jellytidy
jellytidy --fix-tags        # also fix tags on files already in your libraries

jellytidy-subs --dry-run
jellytidy-subs              # use the zips in subtitle_zips
jellytidy-subs FILE...      # use these .zip or .srt files
```

## What it does with your files

**`jellytidy`**

- Recognises episodes by names such as `S01E02`, `1x02` or `Temporada 1 Capitulo 2`, and movies by the year in the name.
  Anything unclear stays where it is, with the reason.
- Skips downloads that are unfinished, in use, or changed in the last 2 minutes.
- Never overwrites another download.
- Fixes tags without re-encoding. The original is replaced only after the video, audio, subtitles and
  chapters of the new copy are checked to be identical.
- For episodes, moves subtitle files in your language only. The others stay in the download folder.

**`jellytidy-subs`**

- Corrects a constant shift, a shift that changes mid-episode (ad breaks) and frame rate differences.
- With several versions of one episode, uses the one that fits the audio best.
- Skips episodes that already have subtitles in your language, and leaves out files in another
  language or that don't match the audio.
- Never changes the zips or existing subtitles. Results are saved as UTF-8, named `<episode>.<language>.srt`.

## Limits

- Files can't be moved between disks. Windows is not supported.
- `jellytidy-subs` handles episodes, not movies, and only `.srt` files.
- Its timing checks were tuned on Spanish subtitles. Other languages are recognised, but their timing has had less testing.

## Contributing

Bug reports with the exact filename and the tool's output are very useful. Before a pull request, run:

```
python3 test_jellytidy.py
python3 test_jellytidy_subs.py
```

The tests only use temporary folders.

## License

[MIT](LICENSE)
