import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def sample():
    from quantanalyst.sample import sample_dataset

    return sample_dataset()
