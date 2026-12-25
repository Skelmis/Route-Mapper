import pytest

from skelmis.route_mapper import file_to_api_classes, transform_ast_to_routes


def _source(body: str = "", *, attrs: str = "", modifiers: str = "public") -> str:
    return f"{attrs}\n{modifiers} class FooController : ControllerBase {{ {body} }}"


@pytest.fixture
def parse():
    """Build a FooController around `body` and return its ast.APIClass."""
    return lambda body="", **kwargs: file_to_api_classes(_source(body, **kwargs))[0]


@pytest.fixture
def route_map(parse):
    """Same as `parse`, but return the transform.APIClass."""
    return lambda body="", **kwargs: transform_ast_to_routes(parse(body, **kwargs))
