import pytest

from skelmis.route_mapper import (
    file_to_api_classes,
    file_to_classes,
    get_controllers,
    transform_ast_to_routes,
)


@pytest.fixture
def map_files():
    """Read each source as its own file, returning the controllers by name."""

    def build(*sources):
        classes_per_file = {i: file_to_classes(source) for i, source in enumerate(sources)}
        return {
            api_class.class_name: transform_ast_to_routes(api_class)
            for api_classes in get_controllers(classes_per_file).values()
            for api_class in api_classes
        }

    return build


@pytest.mark.parametrize(
    "base_attrs, child_attrs, method_attrs, required, policies, inherited",
    [
        ("[Authorize]", "", "", True, [], []),
        ('[Authorize("B")]', "", "", True, [], ["B"]),
        ('[Authorize("B")]', '[Authorize("C")]', '[Authorize("M")]', True, ["M"], ["C", "B"]),
        # AllowAnonymous wins from any level
        ("[Authorize]", "[AllowAnonymous]", "", False, [], []),
        ("[AllowAnonymous]", '[Authorize("C")]', "", False, [], []),
        ("", "", "", False, [], []),
    ],
)
def test_auth_is_inherited_from_another_file(
    map_files, base_attrs, child_attrs, method_attrs, required, policies, inherited
):
    controllers = map_files(
        f"{child_attrs} class FooController : BaseController {{ "
        f"{method_attrs} public int A() {{}} }}",
        f"{base_attrs} abstract class BaseController : ControllerBase {{}}",
    )
    (route,) = controllers["FooController"].routes
    assert route.requires_authentication is required
    assert route.authorisation_policies == policies
    assert route.inherited_authorisation_policies == inherited


@pytest.mark.parametrize(
    "child_attrs, expected",
    [
        ("", ["api/Foo/a"]),
        # Any route on the child replaces all of the base's
        ('[Route("child")]', ["child/a"]),
    ],
)
def test_class_route_is_inherited(map_files, child_attrs, expected):
    controllers = map_files(
        f"{child_attrs} class FooController : BaseController {{ "
        f'[HttpGet("a")] public int A() {{}} }}',
        '[Route("api/[controller]")] abstract class BaseController {}',
    )
    assert controllers["FooController"].routes[0].accessible_at_urls == expected


def test_inheritance_goes_up_several_levels(map_files):
    controllers = map_files(
        "class FooController : Middle { public int A() {} }",
        "abstract class Middle : N.Base<int> {}",
        '[Authorize("P")] [Route("api")] abstract class Base<T> : ControllerBase {}',
        # Same name, but not generic, so a different class
        "class Base {}",
    )
    foo = controllers["FooController"]
    assert foo.authorisation_policies == ["P"]
    assert foo.base_api_route == ["api"]
    assert foo.unresolved_base_class is None


def test_base_methods_become_routes_on_each_child(map_files):
    controllers = map_files(
        """[Route("[controller]")] abstract class BaseController {
            [HttpGet("list")] [Authorize("P")] public int List() {}
            [NonAction] public int Helper() {}
            protected int Hidden() {}
        }""",
        "class FooController : BaseController { public int Own() {} }",
        "class BarController : BaseController {}",
    )
    assert list(controllers) == ["FooController", "BarController"]
    assert [route.method_name for route in controllers["FooController"].routes] == ["Own", "List"]

    (route,) = controllers["BarController"].routes
    assert route.controller == "BarController"
    assert route.accessible_at_urls == ["Bar/list"]
    assert route.authorisation_policies == ["P"]


@pytest.mark.parametrize(
    "child_method, expected",
    [
        # Attributes are inherited, but a route on the override replaces the base's
        ("public override int A(Foo x) {}", [(["GET"], ["/a"], ["P"])]),
        ('[HttpPost("b")] public override int A(Foo x) {}', [(["POST"], ["/b"], ["P"])]),
        ("[NonAction] public override int A(Foo x) {}", []),
        # An overload is another method
        ('[HttpGet("c")] public int A() {}', [(["GET"], ["/c"], []), (["GET"], ["/a"], ["P"])]),
    ],
)
def test_overridden_methods(map_files, child_method, expected):
    controllers = map_files(
        f"class FooController : BaseController<Foo> {{ {child_method} }}",
        """abstract class BaseController<T> {
            [HttpGet("a")] [Authorize("P")] public virtual int A(T x) {}
        }""",
    )
    assert [
        (route.supported_http_verbs, route.accessible_at_urls, route.authorisation_policies)
        for route in controllers["FooController"].routes
    ] == expected


@pytest.mark.parametrize(
    "base, expected",
    [
        # Overrides of framework methods aren't actions
        ("Controller", ["A"]),
        ("MyBase", ["A"]),
        # This could override an action we can't see
        ("LibController", ["Json", "A"]),
    ],
)
def test_overrides_of_methods_outside_the_source(map_files, base, expected):
    controllers = map_files(
        f"class FooController : {base} {{ "
        f"public override int Json(Foo x) {{}} public int A() {{}} }}",
        "abstract class MyBase : Controller {}",
    )
    assert [route.method_name for route in controllers["FooController"].routes] == expected


@pytest.mark.parametrize(
    "sources, expected",
    [
        (["class Foo : MyBase {}", "abstract class MyBase : ControllerBase {}"], ["Foo"]),
        (["class Foo : MyBase {}", "[ApiController] class MyBase {}"], ["Foo", "MyBase"]),
        (["class Foo : MyBase {}", "class MyBase {}"], []),
        (["class FooController : MyBase {}", "[NonController] class MyBase {}"], []),
        (["abstract class FooController {}"], []),
    ],
)
def test_base_class_decides_what_is_a_controller(map_files, sources, expected):
    assert list(map_files(*sources)) == expected


@pytest.mark.parametrize(
    "sources, expected",
    [
        (["class FooController : ControllerBase {}"], None),
        (["class FooController : IFoo {}"], None),
        (["class FooController {}"], None),
        (["class FooController : Lib.LibController {}"], "LibController"),
        # The base's own base is the one missing
        (
            ["class FooController : Mid {}", "abstract class Mid : LibController {}"],
            "LibController",
        ),
        # Two matches, so guessing could pick the wrong auth
        (
            [
                "class FooController : MyBase {}",
                "namespace A { [Authorize] abstract class MyBase {} }",
                "namespace B { abstract class MyBase {} }",
            ],
            "MyBase",
        ),
        (
            [
                "class FooController : Controller {}",
                "namespace A { [Authorize] abstract class Controller {} }",
                "namespace B { abstract class Controller {} }",
            ],
            "Controller",
        ),
        # Named after the library class it extends
        (["class FooController : Lib.FooController {}"], "FooController"),
        (
            ["class FooController : BController {}", "class BController : FooController {}"],
            "FooController",
        ),
    ],
)
def test_unresolved_base_class_is_reported(map_files, sources, expected):
    assert map_files(*sources)["FooController"].unresolved_base_class == expected


def test_project_class_named_like_the_framework_one(map_files):
    controllers = map_files(
        "class FooController : Controller { public int A() {} }",
        "[Authorize] abstract class Controller : Microsoft.AspNetCore.Mvc.Controller {}",
    )
    assert controllers["FooController"].routes[0].requires_authentication is True
    assert controllers["FooController"].unresolved_base_class is None


def test_single_file_links_its_own_classes():
    (foo,) = file_to_api_classes(
        "[Authorize] abstract class MyBase : ControllerBase {} class Foo : MyBase {}"
    )
    assert foo.class_name == "Foo"
    assert foo.has_authorize_attribute is True


def test_linking_does_not_modify_its_input():
    classes = file_to_classes(
        "[Authorize] class BController {} class FooController : BController {}"
    )
    before = [api_class.as_dict() for api_class in classes]

    get_controllers({"a.cs": classes})

    assert [api_class.as_dict() for api_class in classes] == before
