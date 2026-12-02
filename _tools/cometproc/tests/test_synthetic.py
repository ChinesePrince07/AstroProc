"""pytest entry point for the end-to-end synthetic check (python -m pytest)."""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _synthetic_check():
    """This folder's synthetic_check.py, loaded fresh under a name of its own: other tools' tests
    have a synthetic_check too, and a pytest run from the repository's root imports them all."""
    spec = importlib.util.spec_from_file_location("cometproc_synthetic_check", HERE / "synthetic_check.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_synthetic_pipeline():
    assert _synthetic_check().main() == 0


def test_synthetic_pipeline_fits():
    """The same night written as FITS subs (as from an astronomy camera), read with the real readers."""
    assert _synthetic_check().main("fits") == 0
