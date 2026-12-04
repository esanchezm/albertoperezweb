"""Build responsive copies of photographic JPEGs before Hugo runs.

Other formats and non-RGB/grayscale JPEGs use the site's original-image
fallback: do not flatten transparency, discard frames or guess a color space.
Run from anywhere: python scripts/generate_webphotos.py [--root SITE].
"""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps

WIDTHS = (800, 1600, 2560)


def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            name.chmod(0o644)
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)


def generate(root):
    static = root / 'static'
    sources = static / 'images'
    output = static / 'web-images'
    data = root / 'data'
    for directory in (static, sources, output, data):
        if directory.is_symlink():
            raise ValueError(f'Refusing symlink directory: {directory}')
    output.mkdir(parents=True, exist_ok=True)
    data.mkdir(exist_ok=True)
    manifest = {}
    for path in sorted(sources.rglob('*')):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {'.jpg', '.jpeg'}:
            continue
        with Image.open(path) as original:
            if original.format != 'JPEG' or original.mode not in {'RGB', 'L'}:
                print(f'Using original: {path} ({original.format}, {original.mode})', file=sys.stderr)
                continue
            with ImageOps.exif_transpose(original) as image:
                w, h = image.size
                variants = []
                for width in sorted({min(w, n) for n in WIDTHS}):
                    height = max(1, round(h * width / w))
                    with image.resize((width, height), Image.Resampling.LANCZOS) as resized:
                        buf = BytesIO()
                        resized.save(buf, 'JPEG', quality=95, progressive=True, optimize=True,
                                     subsampling=0, icc_profile=image.info.get('icc_profile'))
                    encoded = buf.getvalue()
                    name = f'{sha256(encoded).hexdigest()}-{width}.jpg'
                    atomic_write(output / name, encoded)
                    variants.append(dict(url=f'/web-images/{name}', width=width, height=height))
                manifest['/' + path.relative_to(static).as_posix()] = dict(variants=variants, width=w, height=h)
    # Publish only a complete manifest. Never prune the tree on a developer's machine.
    atomic_write(data / 'webphotos.json', (json.dumps(manifest, indent=2) + '\n').encode())
    print(f'{len(manifest)} photos; {sum(len(m["variants"]) for m in manifest.values())} variants')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    generate(parser.parse_args().root.resolve())
