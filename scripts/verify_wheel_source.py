"""Verify that installable package contents match this source checkout."""
from argparse import ArgumentParser
from email.parser import BytesParser
from pathlib import Path
import re
from zipfile import ZipFile


def verify(wheel, root):
    sources = {
        item.relative_to(root/"src").as_posix(): item
        for item in (root/"src"/"omnicad").rglob("*")
        if item.is_file() and "__pycache__" not in item.parts and item.suffix != ".pyc"
    }
    version = re.search(rb'^version\s*=\s*"([^"]+)"', (root/"pyproject.toml").read_bytes(), re.M)
    if not version:
        raise ValueError("Missing package version")
    with ZipFile(wheel) as package:
        if package.testzip() is not None:
            raise ValueError("Invalid wheel archive")
        contents = [name for name in package.namelist() if name.startswith("omnicad/")]
        if set(contents) != sources.keys() or len(contents) != len(sources):
            raise ValueError("Wheel package manifest differs from the source directory")
        for name in contents:
            expected = sources[name].read_bytes().replace(b"\r\n",b"\n")
            if package.read(name).replace(b"\r\n",b"\n") != expected:
                raise ValueError(f"Wheel payload differs: {name}")
        metadata = next(name for name in package.namelist() if name.endswith(".dist-info/METADATA"))
        if BytesParser().parsebytes(package.read(metadata))["Version"] != version[1].decode("ascii"):
            raise ValueError("Wheel version differs from pyproject.toml")
    return len(sources)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("wheel",type=Path)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print(f"Wheel matches source ({verify(args.wheel,args.root)} package files)")
