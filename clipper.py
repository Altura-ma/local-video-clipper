#!/usr/bin/env python3
"""Local, dependency-free CLI wrapper around FFmpeg for vertical video clips."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


MAX_START = Decimal(86400)
MAX_DURATION = Decimal(600)
MAX_BATCH_CLIPS = 100
MAX_BATCH_DURATION = Decimal(3600)
MAX_MANIFEST_BYTES = 256 * 1024
DEMUXERS = {".mp4": "mov", ".mov": "mov", ".mkv": "matroska", ".webm": "matroska", ".avi": "avi"}


class ClipperError(Exception):
    """An actionable invalid input or clipping error."""


def timestamp(value: object, *, field: str, allow_zero: bool) -> Decimal:
    """Parse seconds or HH:MM:SS[.ms] without floating-point rounding."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ClipperError(f"{field} must be seconds or HH:MM:SS.mmm")
    raw = str(value)
    if len(raw) > 40 or raw.strip() != raw:
        raise ClipperError(f"invalid {field}: use seconds or HH:MM:SS.mmm")
    try:
        if ':' in raw:
            parts = raw.split(':')
            if len(parts) != 3 or not all(p.isascii() and p.isdecimal() for p in parts[:2]):
                raise InvalidOperation
            hours, minutes = map(int, parts[:2])
            seconds = Decimal(parts[2])
            if not seconds.is_finite() or not (0 <= seconds < 60) or minutes >= 60:
                raise InvalidOperation
            number = Decimal(hours * 3600 + minutes * 60) + seconds
        else:
            number = Decimal(raw)
        if not number.is_finite() or number < 0 or (not allow_zero and number <= 0):
            raise InvalidOperation
        maximum = MAX_START if allow_zero else MAX_DURATION
        if number > maximum or number != number.quantize(Decimal('0.001')):
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        minimum = '0' if allow_zero else '0.001'
        maximum = "86400" if allow_zero else "600"
        raise ClipperError(f"{field} must be between {minimum} and {maximum} seconds, at millisecond precision") from None
    # Canonicalize precision so hostile zero exponents never expand to huge strings.
    return number.quantize(Decimal('0.001'))


def fmt_seconds(value: Decimal) -> str:
    return format(value, 'f')


def resolve_local(value: object, *, root: Path | None, output: bool = False) -> Path:
    if not isinstance(value, (str, os.PathLike)) or not str(value) or '\x00' in str(value):
        raise ClipperError("file paths must be nonempty local paths")
    path = Path(value)
    if root is not None:
        if path.is_absolute():
            raise ClipperError("manifest paths must be relative to the manifest directory")
        path = root / path
    if output and path.is_symlink():
        raise ClipperError(f"refusing symlink output: {path.name}")
    try:
        resolved = path.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ClipperError(f"cannot resolve path: {path.name}") from exc
    if root is not None and not resolved.is_relative_to(root):
        raise ClipperError("manifest paths must stay inside the manifest directory")
    return resolved


@dataclass(frozen=True)
class Clip:
    source: Path
    output: Path
    start: Decimal
    duration: Decimal
    mode: str = 'crop'
    size: int = 1080

    @property
    def dimensions(self) -> tuple[int, int]:
        return self.size, self.size * 16 // 9


def clip_spec(source: object, output: object, start: object, duration: object,
              mode: object = 'crop', size: object = 1080, *, root: Path | None = None,
              overwrite: bool = False) -> Clip:
    inp = resolve_local(source, root=root)
    out = resolve_local(output, root=root, output=True)
    if inp.suffix.lower() not in DEMUXERS or not inp.is_file():
        raise ClipperError("input must be an existing regular MP4, MOV, MKV, WebM or AVI file")
    if out.suffix.lower() != '.mp4' or not out.parent.is_dir():
        raise ClipperError("output must be an MP4 path with an existing parent directory")
    if inp == out or (out.exists() and os.path.samefile(inp, out)):
        raise ClipperError("output must be different from input")
    if out.exists() and (not out.is_file() or not overwrite):
        raise ClipperError(f"output already exists: {out.name}; use --overwrite only if intentional")
    if not isinstance(mode, str) or mode not in ('crop', 'fit'):
        raise ClipperError("mode must be crop or fit")
    if type(size) is not int or size not in (720, 1080):
        raise ClipperError("size must be 720 or 1080 (vertical width)")
    return Clip(inp, out, timestamp(start, field='start', allow_zero=True),
                timestamp(duration, field='duration', allow_zero=False), mode, size)


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ClipperError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_manifest(path: Path, *, overwrite: bool = False) -> list[Clip]:
    """Preflight the whole batch; every path must stay under its directory."""
    try:
        path = path.resolve(strict=True)
        if not path.is_file():
            raise ClipperError("manifest must be a regular JSON file")
        with path.open('rb') as stream:
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ClipperError("manifest exceeds 256 KiB")
        data = json.loads(raw, object_pairs_hook=reject_duplicate_keys, parse_float=Decimal)
    except (OSError, ValueError, UnicodeError, RecursionError, RuntimeError) as exc:
        raise ClipperError(f"cannot read JSON manifest: {exc}") from exc
    if not isinstance(data, dict) or set(data) != {'clips'} or not isinstance(data['clips'], list):
        raise ClipperError('manifest must be an object containing a "clips" list')
    rows = data['clips']
    if not 1 <= len(rows) <= MAX_BATCH_CLIPS:
        raise ClipperError("batch must contain 1–100 clips")
    required = {'input', 'output', 'start', 'duration'}
    allowed = required | {'mode', 'size'}
    clips = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not required <= set(row) <= allowed:
            raise ClipperError(f"clip {i}: expected input, output, start, duration, optional mode and size")
        try:
            clips.append(clip_spec(row['input'], row['output'], row['start'], row['duration'],
                                   row.get('mode', 'crop'), row.get('size', 1080),
                                   root=path.parent, overwrite=overwrite))
        except ClipperError as exc:
            raise ClipperError(f"clip {i}: {exc}") from exc
    outputs = [c.output for c in clips]
    if len({str(p).casefold() for p in outputs}) != len(outputs):
        raise ClipperError("manifest has duplicate output paths")
    for output in outputs:
        for clip in clips:
            if output == clip.source or (output.exists() and os.path.samefile(output, clip.source)):
                raise ClipperError("batch output cannot overwrite any batch input")
    if sum((c.duration for c in clips), Decimal(0)) > MAX_BATCH_DURATION:
        raise ClipperError("batch total duration cannot exceed 3600 seconds")
    return clips


def video_filter(clip: Clip) -> str:
    width, height = clip.dimensions
    # Normalize non-square source pixels before the aspect-ratio calculation.
    normalize = "scale=w='max(2,2*trunc(iw*if(gt(sar,0),sar,1)/2))':h=ih,setsar=1"
    if clip.mode == 'crop':
        framing = (f"scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                   f"crop={width}:{height}")
    else:
        framing = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    return f"{normalize},{framing},setsar=1"


def build_command(binary: str, clip: Clip, *, destination: Path | None = None) -> list[str]:
    """Produce an argv array; never interpolate user text into shell or filters."""
    target = destination if destination is not None else clip.output
    return [binary, '-hide_banner', '-nostdin', '-loglevel', 'warning', '-n',
            '-ss', fmt_seconds(clip.start), '-protocol_whitelist', 'file',
            '-f', DEMUXERS[clip.source.suffix.lower()], '-i', str(clip.source),
            '-t', fmt_seconds(clip.duration), '-map', '0:v:0', '-map', '0:a:0?',
            '-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1',
            '-vf', video_filter(clip), '-c:v', 'libx264', '-preset', 'fast',
            '-crf', '22', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k',
            '-movflags', '+faststart', '-abort_on', 'empty_output', '-f', 'mp4', str(target)]


def ffmpeg_binary(name: str) -> str:
    executable = shutil.which(name)
    if not executable:
        raise ClipperError('FFmpeg not found; install FFmpeg separately and ensure it is on PATH')
    executable = str(Path(executable).resolve())
    try:
        check = subprocess.run([executable, '-version'], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ClipperError(f"FFmpeg could not start: {exc}") from exc
    if check.returncode != 0:
        detail = check.stderr.decode('utf-8', errors='replace').splitlines()
        message = ' '.join(detail[:2]) or f"exit status {check.returncode}"
        raise ClipperError(f"FFmpeg is not working: {message}")
    return executable


def render(binary: str, clip: Clip, *, overwrite: bool = False) -> None:
    # Render to a private, same-filesystem temporary directory. A failed encode
    # does not leave a partial output. Use an atomic non-overwrite hard link.
    try:
        with tempfile.TemporaryDirectory(prefix='.clipper-', dir=clip.output.parent) as temp:
            tmp = Path(temp) / 'render.mp4'
            result = subprocess.run(build_command(binary, clip, destination=tmp), check=False)
            if result.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
                raise ClipperError(f"FFmpeg failed to render {clip.output.name} (exit {result.returncode})")
            if overwrite:
                if clip.output.is_symlink() or (clip.output.exists() and not clip.output.is_file()):
                    raise ClipperError("refusing to overwrite a symlink or non-regular file")
                os.replace(tmp, clip.output)
            else:
                os.link(tmp, clip.output)
    except FileExistsError:
        raise ClipperError(f"output already exists: {clip.output.name}") from None
    except OSError as exc:
        raise ClipperError(f"cannot write {clip.output.name}: {exc}") from exc


def options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--ffmpeg', default='ffmpeg', metavar='PATH', help='FFmpeg executable (default: PATH lookup)')
    parser.add_argument('--dry-run', action='store_true', help='validate and print planned arguments as JSON, without invoking FFmpeg')
    parser.add_argument('--overwrite', action='store_true', help='explicitly replace existing output files (never the source)')


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description='Turn local videos into vertical 9:16 clips for Shorts, TikTok and Reels.')
    p.add_argument('--version', action='version', version='local-video-clipper 0.1.0')
    commands = p.add_subparsers(dest='command', required=True)
    single = commands.add_parser('clip', help='cut one clip from a local video')
    single.add_argument('input', help='local MP4, MOV, MKV, WebM or AVI source')
    single.add_argument('output', help='destination MP4; parent directory must exist')
    single.add_argument('--start', required=True, help='start, in seconds or HH:MM:SS.mmm')
    single.add_argument('--duration', required=True, help='duration, in seconds or HH:MM:SS.mmm (max 600s)')
    single.add_argument('--mode', choices=['crop', 'fit'], default='crop', help='center crop or fit with black padding')
    single.add_argument('--size', type=int, choices=[720, 1080], default=1080, help='vertical width in pixels (default: 1080)')
    options(single)
    batch = commands.add_parser('batch', help='render a JSON manifest of clips')
    batch.add_argument('manifest', type=Path, help='JSON; relative input/output paths stay inside its directory')
    options(batch)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == 'clip':
            clips = [clip_spec(args.input, args.output, args.start, args.duration,
                               args.mode, args.size, overwrite=args.overwrite)]
        else:
            clips = read_manifest(args.manifest, overwrite=args.overwrite)
        if args.dry_run:
            planned = [{'output': str(c.output), 'overwrite': args.overwrite,
                        'ffmpeg_argv': build_command(args.ffmpeg, c)} for c in clips]
            print(json.dumps(planned, indent=2, ensure_ascii=False))
            return 0
        binary = ffmpeg_binary(args.ffmpeg)
        for i, clip in enumerate(clips, 1):
            print(f"[{i}/{len(clips)}] Rendering {clip.output.name}", flush=True)
            render(binary, clip, overwrite=args.overwrite)
        print(f"Done: {len(clips)} clip(s).")
        return 0
    except ClipperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('Interrupted.', file=sys.stderr)
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
