import contextlib
from decimal import Decimal
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import clipper


class ClipperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "input with spaces.mp4"
        self.source.touch()
        self.output = self.root / "out.mp4"

    def spec(self, **kw):
        defaults = dict(source=self.source, output=self.output, start='1.25', duration='12')
        defaults.update(kw)
        return clipper.clip_spec(**defaults)

    def manifest(self, rows):
        p = self.root / 'manifest.json'
        p.write_text(json.dumps({'clips': rows}), encoding='utf-8')
        return p

    def row(self, **kw):
        row = dict(input=self.source.name, output=self.output.name, start=0, duration=12)
        row.update(kw)
        return row

    def test_seconds_and_clock(self):
        self.assertEqual(clipper.timestamp('00:01:02.500', field='start', allow_zero=True), Decimal('62.5'))
        self.assertEqual(self.spec().dimensions, (1080, 1920))
        self.assertEqual(self.spec(size=720).dimensions, (720, 1280))

    def test_invalid_times(self):
        for value in ('NaN', 'Infinity', '-1', '00:99:00', '00:00:60', '0.00001', ' 1', True, '', 10000000):
            with self.subTest(value=value), self.assertRaises(clipper.ClipperError):
                self.spec(duration=value)
        with self.assertRaises(clipper.ClipperError):
            self.spec(duration=0)

    def test_argument_list_and_fixed_filter(self):
        clip = self.spec(mode='crop', size=720)
        argv = clipper.build_command('ffmpeg', clip)
        self.assertEqual(argv[argv.index('-i') + 1], str(self.source))
        self.assertEqual(argv[argv.index('-protocol_whitelist') + 1], 'file')
        self.assertIn('0:a:0?', argv)
        self.assertIn('-n', argv)
        self.assertIn('crop=720:1280', argv[argv.index('-vf') + 1])
        self.assertIn('pad=1080:1920', clipper.video_filter(self.spec(mode='fit')))
        self.assertEqual(argv[-1], str(self.output))

    def test_reject_same_output(self):
        with self.assertRaises(clipper.ClipperError):
            self.spec(output=self.source, overwrite=True)

    def test_reject_existing_output(self):
        self.output.touch()
        with self.assertRaises(clipper.ClipperError):
            self.spec()
        self.assertEqual(self.spec(overwrite=True).output, self.output)

    def test_reject_symlink_output(self):
        try:
            self.output.symlink_to(self.source)
        except OSError:
            self.skipTest('symlinks not available')
        with self.assertRaises(clipper.ClipperError):
            self.spec(overwrite=True)

    def test_batch_preflight_valid(self):
        p = self.manifest([self.row(), self.row(output='second.mp4', mode='fit', size=720, start='00:00:05')])
        clips = clipper.read_manifest(p)
        self.assertEqual(len(clips), 2)
        self.assertEqual(clips[1].start, Decimal(5))

    def test_manifest_rejects_escape_and_absolute(self):
        for output in ('../escape.mp4', str(self.output)):
            with self.subTest(output=output), self.assertRaises(clipper.ClipperError):
                clipper.read_manifest(self.manifest([self.row(output=output)]))

    def test_manifest_rejects_symlink_escape(self):
        try:
            (self.root / 'outside').symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest('symlinks not available')
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([self.row(output='outside/escape.mp4')]))

    def test_manifest_rejects_duplicate_destination(self):
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([self.row(), self.row()]))

    def test_manifest_rejects_preflight_input_overwrite(self):
        second = self.root / 'second.mp4'
        second.touch()
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([
                self.row(output=second.name), self.row(input=second.name, output='third.mp4')
            ]), overwrite=True)

    def test_manifest_rejects_unknown_key(self):
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([self.row(extra=True)]))

    def test_manifest_rejects_duplicate_keys(self):
        p = self.root / 'manifest.json'
        p.write_text('{"clips": [], "clips": []}', encoding='utf-8')
        with self.assertRaisesRegex(clipper.ClipperError, 'duplicate JSON key'):
            clipper.read_manifest(p)

    def test_manifest_limits(self):
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([self.row(output=f'out{i}.mp4') for i in range(101)]))
        with self.assertRaises(clipper.ClipperError):
            clipper.read_manifest(self.manifest([self.row(output=f'out{i}.mp4', duration=600) for i in range(7)]))

    def test_cli_dry_run_does_not_invoke_ffmpeg(self):
        with patch('clipper.subprocess.run') as run, contextlib.redirect_stdout(io.StringIO()) as stdout:
            code = clipper.main(['clip', str(self.source), str(self.output), '--start', '1', '--duration', '10', '--dry-run'])
        self.assertEqual(code, 0)
        run.assert_not_called()
        self.assertEqual(json.loads(stdout.getvalue())[0]['output'], str(self.output))
        self.assertFalse(self.output.exists())

    def test_successful_render_uses_temp_then_atomic_link(self):
        clip = self.spec()
        def fake_run(argv, **kwargs):
            self.assertNotEqual(argv[-1], str(self.output))
            Path(argv[-1]).write_bytes(b'simulated MP4')
            return subprocess.CompletedProcess(argv, 0)
        with patch('clipper.subprocess.run', side_effect=fake_run):
            clipper.render('ffmpeg', clip)
        self.assertEqual(self.output.read_bytes(), b'simulated MP4')
        self.assertEqual(list(self.root.glob('.clipper-*')), [])

    def test_failed_render_leaves_no_partial_output(self):
        def fake_run(argv, **kwargs):
            Path(argv[-1]).write_bytes(b'partial')
            return subprocess.CompletedProcess(argv, 1)
        with patch('clipper.subprocess.run', side_effect=fake_run), self.assertRaises(clipper.ClipperError):
            clipper.render('ffmpeg', self.spec())
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob('.clipper-*')), [])

    def test_late_destination_is_not_overwritten(self):
        def fake_run(argv, **kwargs):
            Path(argv[-1]).write_bytes(b'new')
            self.output.write_bytes(b'other writer')
            return subprocess.CompletedProcess(argv, 0)
        with patch('clipper.subprocess.run', side_effect=fake_run), self.assertRaises(clipper.ClipperError):
            clipper.render('ffmpeg', self.spec())
        self.assertEqual(self.output.read_bytes(), b'other writer')


def healthy(name):
    binary = shutil.which(name)
    if not binary:
        return False
    try:
        return subprocess.run([binary, '-version'], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@unittest.skipUnless(healthy('ffmpeg') and healthy('ffprobe'), 'working FFmpeg/ffprobe not installed')
class RealFFmpegSmokeTests(unittest.TestCase):
    def test_synthetic_source_crop_fit_and_audio(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'synthetic.mp4'
            subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                            '-f', 'lavfi', '-i', 'testsrc2=size=480x270:rate=15',
                            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100',
                            '-t', '3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                            '-c:a', 'aac', str(source)], check=True, timeout=60)
            p = root / 'manifest.json'
            p.write_text(json.dumps({'clips': [
                {'input': source.name, 'output': 'crop.mp4', 'start': 0.5,
                 'duration': 1.5, 'mode': 'crop', 'size': 720},
                {'input': source.name, 'output': 'fit.mp4', 'start': 1,
                 'duration': 1.5, 'mode': 'fit', 'size': 720}
            ]}), encoding='utf-8')
            subprocess.run([sys.executable, str(Path(clipper.__file__)), 'batch', str(p)], check=True, timeout=120)
            for name in ['crop.mp4', 'fit.mp4']:
                info = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams',
                                                '-show_format', '-of', 'json', str(root / name)], timeout=15)
                data = json.loads(info)
                video = next(s for s in data['streams'] if s['codec_type'] == 'video')
                self.assertEqual((video['width'], video['height']), (720, 1280))
                self.assertEqual(video['codec_name'], 'h264')
                self.assertTrue(any(s['codec_type'] == 'audio' and s['codec_name'] == 'aac' for s in data['streams']))
                self.assertAlmostEqual(float(data['format']['duration']), 1.5, delta=0.25)


if __name__ == '__main__':
    unittest.main()
