"""Run destructive asset tests on a private copy, keeping the normal relative layout."""

from contextlib import contextmanager
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory


@contextmanager
def trial_build():
    source = Path(__file__).resolve().parent
    with TemporaryDirectory(dir=source.parents[2] / ".tools") as temp:
        directory = Path(temp) / "apps/web/install"
        copytree(source, directory)
        for name in ("public", "src", "node_modules"):
            (directory.parent / name).symlink_to(source.parent / name, target_is_directory=True)
        yield directory, Path(temp) / ".tools/companion/dist"
