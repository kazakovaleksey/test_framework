import pytest


@pytest.fixture
def interface(request):
    return request.param
