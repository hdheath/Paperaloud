import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory):
    from make_pdf import build
    p = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    build(str(p))
    return p
