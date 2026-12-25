import json
import re
from pathlib import Path

import pytest

from skelmis.route_mapper import file_to_api_class, file_to_api_classes

README = Path(__file__).parent.parent / "readme.md"


def test_readme_example_output_is_accurate():
    readme = README.read_text(encoding="utf-8")
    source = re.search(r"```c#\n(.*?)```", readme, re.DOTALL).group(1)
    expected = json.loads(re.search(r"```json\n(.*?)```", readme, re.DOTALL).group(1))

    assert file_to_api_class(source).as_dict() == expected


def test_file_without_a_class_returns_none():
    assert file_to_api_class("public interface IFoo {}") is None


@pytest.mark.parametrize("namespace", ["namespace X.Y; %s", "namespace X.Y { %s }"])
def test_class_is_found_inside_namespace(namespace):
    assert file_to_api_class(namespace % "public class FooController {}").class_name == (
        "FooController"
    )


@pytest.mark.parametrize(
    "source",
    [
        "public class FooController {} public class FooDto {}",
        "public class FooController { public class FooDto {} }",
    ],
)
def test_controller_is_kept_when_file_has_other_classes(source):
    assert file_to_api_class(source).class_name == "FooController"


@pytest.mark.parametrize(
    "source, expected",
    [
        ("class FooController {} class BarController {}", ["FooController", "BarController"]),
        ("class FooDto {} class FooController {}", ["FooController"]),
        # The name doesn't matter with an attribute or a controller as the base class
        ("class FooDto {} [ApiController] class Foo {}", ["Foo"]),
        ("[Controller] class Foo {}", ["Foo"]),
        ("class Foo : ControllerBase {}", ["Foo"]),
        ("class Foo : Microsoft.AspNetCore.Mvc.Controller, IFoo {}", ["Foo"]),
        ("class Foo : BaseController<Bar> {}", ["Foo"]),
        ("class Foo(int x) : BaseController(x) {}", ["Foo"]),
        # ASP.NET Core ignores these
        ("[NonController] class FooController {}", []),
        ("class Foo { class BarController {} }", []),
        ("class Foo : IFooController {}", []),
        ("class Foo : Bar {}", []),
    ],
)
def test_every_controller_in_a_file_is_found(source, expected):
    assert [api_class.class_name for api_class in file_to_api_classes(source)] == expected


@pytest.mark.parametrize(
    "modifiers, expected",
    [
        ("public", True),
        ("internal", False),
        ("", False),
        (
            "public sealed",
            True,
        ),
        (
            "public partial",
            True,
        ),
    ],
)
def test_class_visibility(parse, modifiers, expected):
    assert parse(modifiers=modifiers).is_public_class is expected


@pytest.mark.parametrize(
    "modifiers, expected",
    [
        ("public", True),
        ("public async", True),
        ("public override", True),
        ("private", False),
        ("protected", False),
        ("", False),
    ],
)
def test_method_visibility(parse, modifiers, expected):
    (method,) = parse(f"{modifiers} Task<int> A() {{}}").methods
    assert method.is_public_method is expected


@pytest.mark.parametrize(
    "attribute, name, arguments",
    [
        ("[HttpGet]", "HttpGet", None),
        ('[HttpGet("a")]', "HttpGet", ["a"]),
        ('[HttpGet("a", Name = "B")]', "HttpGet", ["a", "Name = B"]),
        ('[Route(@"a/b")]', "Route", ["a/b"]),
        ("[Route(Routes.Base)]", "Route", ["Routes.Base"]),
        ("[Authorize(Policy = Policies.Admin)]", "Authorize", ["Policy = Policies.Admin"]),
        ('[HttpGetAttribute("a")]', "HttpGet", ["a"]),
        ("[Produces<My.Dto>(200)]", "Produces", ["200"]),
        ("[Authorize(nameof(Admin))]", "Authorize", ["nameof(Admin)"]),
        ('[Route(@"")]', "Route", [""]),
        (r'[Route("{id:regex(^\\d+$)}")]', "Route", [r"{id:regex(^\\d+$)}"]),
        ("[Range(1, 10)]", "Range", ["1", "10"]),
        (
            "[HttpGet()]",
            "HttpGet",
            None,
        ),
        (
            '[HttpGet("")]',
            "HttpGet",
            [""],
        ),
        (
            "[Route(My.Routes.Base)]",
            "Route",
            ["My.Routes.Base"],
        ),
        (
            '[Microsoft.AspNetCore.Mvc.HttpGet("a")]',
            "HttpGet",
            ["a"],
        ),
    ],
)
def test_attribute_parsing(parse, attribute, name, arguments):
    (parsed,) = parse(f"{attribute} public int A() {{}}").methods[0].attributes
    assert (parsed.name, parsed.arguments) == (name, arguments)


@pytest.mark.parametrize("attributes", ["[HttpGet, Authorize]", "[HttpGet] [Authorize]"])
def test_multiple_attributes_keep_their_order(parse, attributes):
    parsed = parse(f"{attributes} public int A() {{}}").methods[0].attributes
    assert [attribute.name for attribute in parsed] == ["HttpGet", "Authorize"]


@pytest.mark.parametrize(
    "argument, argument_type, is_nullable, default",
    [
        ("int x", "int", False, None),
        ("int? x", "int", True, None),
        ("Foo? x", "Foo", True, None),
        ("int x = 5", "int", False, "5"),
        ("string? x = null", "string", True, "null"),
        (
            "Foo x",
            "Foo",
            False,
            None,
        ),
        (
            "List<int> x",
            "List<int>",
            False,
            None,
        ),
        (
            "int[] x",
            "int[]",
            False,
            None,
        ),
        (
            "List<int>? x",
            "List<int>",
            True,
            None,
        ),
    ],
)
def test_method_argument_parsing(parse, argument, argument_type, is_nullable, default):
    (parsed,) = parse(f"public int A({argument}) {{}}").methods[0].arguments
    assert parsed.argument_name == "x"
    assert parsed.argument_type == argument_type
    assert parsed.is_nullable is is_nullable
    assert parsed.argument_default == default
    assert parsed.has_default_argument is (default is not None)


@pytest.mark.parametrize(
    "arguments, expected",
    [
        ("params int[] p", [("int[]", "p", False, [])]),
        ("int x, params List<int> p", [("int", "x", False, []), ("List<int>", "p", False, [])]),
        (
            "[FromBody] int x, [FromQuery] params string[]? p",
            [("int", "x", False, ["FromBody"]), ("string[]", "p", True, ["FromQuery"])],
        ),
        ("/* comment */ int x", [("int", "x", False, [])]),
        ("", []),
    ],
)
def test_params_and_comments_in_argument_list(parse, arguments, expected):
    (method,) = parse(f"public int A({arguments}) {{}}").methods
    assert [
        (a.argument_type, a.argument_name, a.is_nullable, [attr.name for attr in a.attributes])
        for a in method.arguments
    ] == expected


@pytest.mark.parametrize(
    "return_type",
    [
        "Task<IActionResult>",
        "IActionResult",
        "void",
        "int[]",
    ],
)
def test_return_type(parse, return_type):
    (method,) = parse(f"public {return_type} A() {{}}").methods
    assert method.method_name == "A"
    assert method.return_type == return_type
