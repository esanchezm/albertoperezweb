import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, JpegImagePlugin

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/generate_webphotos.py'


class WebPhotosTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.images = self.root / 'static/images'
        self.images.mkdir(parents=True)

    def generate(self):
        subprocess.run([sys.executable, SCRIPT, '--root', self.root], check=True)
        return json.loads((self.root / 'data/webphotos.json').read_text())

    def test_oriented_jpeg(self):
        path = self.images / 'frame.JPG'
        exif = Image.Exif()
        exif[274] = 6
        Image.new('RGB', (250, 1000)).save(path, exif=exif, icc_profile=b'profile')
        original = path.read_bytes()
        info = self.generate()['/images/frame.JPG']
        self.assertEqual((info['width'], info['height']), (1000, 250))
        self.assertEqual([v['width'] for v in info['variants']], [800, 1000])
        for v in info['variants']:
            self.assertTrue(v['url'].startswith('/web-images/'))
            with Image.open(self.root / 'static' / v['url'][1:]) as im:
                self.assertEqual(im.size, (v['width'], v['height']))
                self.assertEqual(im.height, im.width // 4)
                self.assertEqual(im.info['icc_profile'], b'profile')
                self.assertTrue(im.info['progressive'])
                self.assertNotIn(274, im.getexif())
                self.assertEqual(JpegImagePlugin.get_sampling(im), 0)
        self.assertEqual(path.read_bytes(), original)

    def test_original_fallback_and_grayscale(self):
        Image.new('CMYK', (16, 20)).save(self.images / 'print.jpg')
        Image.new('RGBA', (16, 20)).save(self.images / 'transparent.png')
        subdir = self.images / 'new album'
        subdir.mkdir()
        for name, icc in [('with', b'gray profile'), ('without', None)]:
            Image.new('L', (16, 20)).save(subdir / f'{name}.jpeg', icc_profile=icc)
        manifest = self.generate()
        self.assertEqual(set(manifest), {'/images/new album/with.jpeg', '/images/new album/without.jpeg'})
        for key, entry in manifest.items():
            self.assertEqual(len(entry['variants']), 1)
            with Image.open(self.root / 'static' / entry['variants'][0]['url'][1:]) as im:
                self.assertEqual(im.mode, 'L')
                self.assertEqual(im.size, (16, 20))
                self.assertEqual(im.info.get('icc_profile'), b'gray profile' if key.endswith('/with.jpeg') else None)
        self.assertEqual(manifest, self.generate())

    def test_does_not_prune_unrelated_files(self):
        output = self.root / 'static/web-images'
        output.mkdir()
        sentinel = output / 'keep.jpg'
        sentinel.write_bytes(b'keep')
        Image.new('RGB', (2700, 100)).save(self.images / 'wide.jpg')
        variants = self.generate()['/images/wide.jpg']['variants']
        self.assertEqual([v['width'] for v in variants], [800, 1600, 2560])
        self.assertEqual(sentinel.read_bytes(), b'keep')
