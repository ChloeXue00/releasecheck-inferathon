import pytest


@pytest.fixture(params=["nightly"])
def release_channel(request):
    return request.param


@pytest.mark.parametrize("release_channel", ["candidate"], indirect=True)
def test_indirect_override(release_channel):
    assert release_channel == "candidate"
