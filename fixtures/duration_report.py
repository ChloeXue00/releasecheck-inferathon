from time import sleep

import pytest


@pytest.fixture
def configured_release():
    sleep(0.2)
    return {"ready": True}


def test_release_ready(configured_release):
    assert configured_release["ready"]
