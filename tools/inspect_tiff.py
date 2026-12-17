
#!/usr/bin/env python3
"""Inspect TIFF files locally using pyvips."""

import argparse
from pathlib import Path
import sys

import pyvips


def get_metadata(image, name):
    """Read a metadata field if it exists."""
    try:
        if image.get_typeof(name) == 0:
            return None
        return image.get(name)
    except Exception:
        return None


def describe(value):
    if value is None:
        return "Not available"
    return str(value)


def inspect_tiff(path: Path) -> bool:
    print("\n" + "=" * 65)
    print(f"FILE: {path.name}")
    print("=" * 65)

    if not path.is_file():
        print("ERROR: File does not exist.")
        return False

    if path.suffix.lower() not in (".tif", ".tiff"):
        print("ERROR: Only .tif and .tiff files are supported.")
        return False

    print(f"File size: {path.stat().st_size / (1024 * 1024):.2f} MB")

    try:
        # Read the TIFF header and metadata.
        header = pyvips.Image.new_from_file(
            str(path),
            access="random"
        )

        page_count = get_metadata(header, "n-pages")
        page_count = int(page_count) if page_count is not None else 1
        page_count = max(1, page_count)

        print("\n--- TIFF Metadata ---")
        print(f"Pages: {page_count}")
        print(f"Combined image size: {header.width} x {header.height}")
        print(f"Page height metadata: {describe(get_metadata(header, 'page-height'))}")
        print(f"Bits per sample: {describe(get_metadata(header, 'bits-per-sample'))}")
        print(f"Compression: {describe(get_metadata(header, 'compression'))}")
        print(f"Photometric: {describe(get_metadata(header, 'photometric'))}")
        print(f"Bands: {header.bands}")
        print(f"Pixel format: {header.format}")
        print(f"Interpretation: {header.interpretation}")
        print(f"X resolution: {header.xres}")
        print(f"Y resolution: {header.yres}")
        print(f"Resolution unit: {describe(get_metadata(header, 'resolution-unit'))}")
        print(f"Orientation: {describe(get_metadata(header, 'orientation'))}")

        # Open each page individually and check its dimensions.
        print("\n--- Page Information ---")

        page_errors = []

        for index in range(page_count):
            try:
                page = pyvips.Image.new_from_file(
                    str(path),
                    page=index,
                    n=1,
                    access="random"
                )

                print(
                    f"Page {index + 1}: "
                    f"{page.width} x {page.height}, "
                    f"bands={page.bands}, "
                    f"format={page.format}, "
                    f"interpretation={page.interpretation}"
                )

            except Exception as error:
                page_errors.append((index + 1, str(error)))
                print(f"Page {index + 1}: FAILED - {error}")

        # Actually decode pixels from the first and last pages.
        # Resize large images before decoding into memory.
        print("\n--- Pixel Decoding Test ---")

        test_pages = sorted(set([0, page_count - 1]))
        decode_errors = []

        for index in test_pages:
            try:
                page = pyvips.Image.new_from_file(
                    str(path),
                    page=index,
                    n=1,
                    access="random"
                )

                scale = min(
                    1.0,
                    1600.0 / max(page.width, page.height)
                )

                if scale < 1.0:
                    result = page.resize(scale, kernel="lanczos3")
                else:
                    result = page

                pixel_data = result.write_to_memory()

                print(
                    f"Page {index + 1}: SUCCESS | "
                    f"Decoded thumbnail: "
                    f"{result.width} x {result.height} | "
                    f"Memory: {len(pixel_data) / 1024:.1f} KB"
                )

            except Exception as error:
                decode_errors.append((index + 1, str(error)))
                print(f"Page {index + 1}: FAILED - {error}")

        print("\n--- Result ---")

        if not page_errors and not decode_errors:
            print("SUCCESS: All pages opened and sample pixels decoded.")
            return True

        print(f"Page errors: {len(page_errors)}")
        print(f"Decoding errors: {len(decode_errors)}")
        return False

    except Exception as error:
        print(f"\nERROR: {type(error).__name__}: {error}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Inspect TIFF files using pyvips."
    )

    parser.add_argument(
        "files",
        nargs="+",
        help="Paths to TIFF files"
    )

    args = parser.parse_args()

    print(f"pyvips version: {pyvips.__version__}")
    print(
        "libvips version: "
        + ".".join(str(pyvips.version(i)) for i in range(3))
    )

    results = []

    for filename in args.files:
        results.append(
            inspect_tiff(Path(filename).expanduser())
        )

    print("\n" + "=" * 65)
    print(f"TOTAL: {len(results)} files")
    print(f"PASSED: {sum(results)}")
    print(f"FAILED: {len(results) - sum(results)}")
    print("=" * 65)

    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
