"""Export the SortWeave master artwork to application icon formats."""

import argparse
from pathlib import Path

from PIL import Image


def main():
    output = Path(__file__).resolve().parents[1] / "src/sortweave/assets"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=output / "icon.png")
    args = parser.parse_args()
    with Image.open(args.source) as source:
        image = source.convert("RGBA")
    if image.width != image.height or image.getchannel("A").getextrema() != (255, 255):
        parser.error("The master icon must be square and fully opaque, without transparency holes.")
    if args.source.resolve() != (output / "icon.png").resolve():
        image.save(output / "icon.png")
    image.resize((44, 44), Image.Resampling.LANCZOS).save(output / "logo.png")
    image.save(output / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    image.resize((1024, 1024), Image.Resampling.LANCZOS).save(output / "icon.icns")
    print(output)


if __name__ == "__main__":
    main()
