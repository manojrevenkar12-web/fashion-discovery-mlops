import pytest

from fdm.study.sim import make_world


@pytest.fixture(scope="session")
def world():
    return make_world("dev")
