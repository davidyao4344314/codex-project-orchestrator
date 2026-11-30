import os
import time
from pathlib import Path

import pytest


def test_pass():
    assert 2 + 2 == 4


def test_fail():
    assert 2 + 2 == 5  # deliberate failure for the isolated runner demo


def test_timeout():
    time.sleep(120)


def test_isolation():
    assert os.getuid() != 0
    with pytest.raises(OSError):
        Path("/project/test_sample.py").open("a").close()
    Path("/tmp/testbridge-scratch").write_text("isolated scratch")
