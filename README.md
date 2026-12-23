# Local Video Clipper

[![Tests](https://github.com/Altura-ma/local-video-clipper/actions/workflows/test.yml/badge.svg)](https://github.com/Altura-ma/local-video-clipper/actions/workflows/test.yml)

[Public documentation and quickstart](https://altura-ma.github.io/local-video-clipper/) · [Documentation en français](README.fr.md) · [Getting started](#quick-start) · [Security](SECURITY.md)

A small, privacy-first, open-source video clipping CLI for turning local long-form videos into vertical 9:16 clips for TikTok, YouTube Shorts and Instagram Reels. Cut precise time ranges, crop or fit the footage and batch-export H.264/AAC MP4 files using FFmpeg.

No cloud account, AI video-generation credits, watermark, network request, or third-party Python package. **You choose the timestamps.** This is a deterministic editor, not automatic highlight detection or a publishing bot.

## Features

- Clip a single time range or process a JSON batch of up to 100 clips.
- Vertical export at 1080 × 1920 (default) or 720 × 1280.
- Center-crop to fill the screen, or fit with black padding to preserve the entire frame.
- Re-encode precisely; retain the first source audio track if one is present.
- Dry-run for inspecting FFmpeg arguments before rendering.
- Local-only inputs, manifest path containment, and no existing output replacement unless explicitly enabled.
- Remove inherited file metadata and chapters from the exported clips; original files remain untouched.

## Requirements

- Python 3.10+ and a working [FFmpeg](https://ffmpeg.org/download.html) executable with H.264 (`libx264`) and AAC encoding support.
- FFprobe is needed only for the integration test.
- A writable output directory on a filesystem that supports hard links for default, atomic no-overwrite publication (e.g. APFS, NTFS, ext4).

Use your OS's trusted FFmpeg package or official installer. Verify `ffmpeg -version` before running a render. This project does not install or update FFmpeg, modify shell settings, or download source media.

## Quick start

Clone [the repository](https://github.com/Altura-ma/local-video-clipper), then run these commands from its directory. On Windows, replace `python3` with `python` if necessary.

```sh
python3 clipper.py --help
python3 clipper.py clip long-video.mp4 short.mp4 --start 00:01:20 --duration 15
```

Preserve the entire frame (useful for recorded presentations or game footage):

```sh
python3 clipper.py clip talk.mp4 excerpt.mp4 --start 82.5 --duration 20 --mode fit --size 720
```

Inspect the argument plan without starting FFmpeg or changing files:

```sh
python3 clipper.py clip long-video.mp4 preview.mp4 --start 30 --duration 12 --dry-run
```

The `clip` command accepts existing local `.mp4`, `.mov`, `.mkv`, `.webm`, and `.avi` files. The destination must be an `.mp4` path whose parent directory already exists. Use `--ffmpeg /path/to/ffmpeg` if your trusted executable is not on PATH. An existing output is refused unless you pass `--overwrite` intentionally.

## Batch clipping

Copy [`examples/clips.json`](examples/clips.json) beside your source video and edit its time ranges, or save your own manifest. The input and output paths must be relative to that manifest directory. The output directories must already exist.

```json
{
  "clips": [
    {
      "input": "long-video.mp4",
      "output": "short-01.mp4",
      "start": "00:01:20.250",
      "duration": 15,
      "mode": "crop"
    },
    {
      "input": "long-video.mp4",
      "output": "short-02.mp4",
      "start": 145,
      "duration": 22,
      "mode": "fit",
      "size": 720
    }
  ]
}
```

```sh
python3 clipper.py batch clips.json --dry-run
python3 clipper.py batch clips.json
```

The entire manifest is validated before rendering begins. Each clip has a duration limit of 600 seconds and a start limit of 24 hours; one batch is limited to 100 clips and 60 minutes of combined output. The tool stops on the first encoding error; complete clips from earlier items remain. If the source ends before a requested end time, FFmpeg may produce a shorter clip. Inspect duration and visual framing before publishing. If FFprobe is installed, check the actual exported duration (seconds) rather than assuming it equals the requested duration:

```sh
ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 short-01.mp4
```

## How rendering works

FFmpeg decodes the chosen interval, normalizes pixel aspect ratio, scales/center-crops or letterboxes it, then encodes H.264 video and AAC audio in an MP4 container with fast-start metadata. Each render is written to a temporary directory on the destination filesystem, then published without overwriting existing files. Source bytes are never edited.

## Creator campaigns

For planning authorized clipping campaigns, AI-video shot prompts, caption checks and an earnings model before rendering, see the independent companion toolkit [Content Rewards Studio](https://github.com/Altura-ma/content-rewards-studio). It prepares JSON manifests compatible with this CLI. It does not automate posting or guarantee rewards.

## Privacy and responsible use

Use videos and audio you own, are licensed to use, or are supplied by a clipping campaign for that purpose. This tool neither grants rights to media nor validates campaign compliance. Disclose sponsorship or AI-generated material where required. It does not retrieve videos from websites, send media to external providers, create AI footage, insert a synthetic voice, automate posting, or inflate views.

See [SECURITY.md](SECURITY.md) for boundaries and trusted-media guidance. FFmpeg is a complex third-party media decoder: keep it up to date and run it only against trusted local media.

## Testing

```sh
python3 -m unittest discover -s tests -v
```

Unit tests use temporary files and a mocked renderer to check argument construction, validation and safe output handling. The integration test makes its own synthetic video and audio, then verifies a real crop and fit export with FFprobe. It skips if a healthy FFmpeg/FFprobe pair is not installed. No private media or external media download is needed.

## Known limitations

- Manual time ranges, not semantic or AI-assisted highlight detection.
- Center crop only; no automatic face/subject tracking.
- No automatic captions, title overlays, transitions or publication automation in this first release.
- Audio is re-encoded rather than bit-for-bit copied; only the first audio track is exported.
- No guarantee of platform approval or views. Review each export before sharing.

## License

MIT. FFmpeg is a separate dependency under its own license; no FFmpeg binary or third-party code is included here.
