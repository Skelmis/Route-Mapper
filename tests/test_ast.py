import json
import re
from pathlib import Path

import pytest

from skelmis.route_mapper import file_to_api_class

README = Path(__file__).parent.parent / "readme.md"


def bug(*values, reason):
    return pytest.param(*values, marks=pytest.mark.xfail(reason=reason))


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
        bug(
            "public class FooController {} public class FooDto {}",
            reason="the last class in the file wins",
        ),
        bug(
            "public class FooController { public class FooDto {} }",
            reason="nested classes replace the controller",
        ),
    ],
)
def test_controller_is_kept_when_file_has_other_classes(source):
    assert file_to_api_class(source).class_name == "FooController"


@pytest.mark.parametrize(
    "modifiers, expected",
    [
        ("public", True),
        ("internal", False),
        ("", False),
        bug("public sealed", True, reason="only the last class modifier is checked"),
        bug("public partial", True, reason="only the last class modifier is checked"),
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
        ("[Range(1, 10)]", "Range", ["1", "10"]),
        bug("[HttpGet()]", "HttpGet", None, reason="empty parentheses become the argument '()'"),
        bug('[HttpGet("")]', "HttpGet", [""], reason="an empty string keeps its quotes"),
        bug(
            "[Route(My.Routes.Base)]",
            "Route",
            ["My.Routes.Base"],
            reason="constants with more than one dot are split",
        ),
        bug(
            '[Microsoft.AspNetCore.Mvc.HttpGet("a")]',
            "HttpGet",
            ["a"],
            reason="namespace-qualified attributes crash the parser",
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
        bug("Foo x", "Foo", False, None, reason="class types are dropped"),
        bug("List<int> x", "List<int>", False, None, reason="generic types are dropped"),
        bug("int[] x", "int[]", False, None, reason="array types are dropped"),
        bug("List<int>? x", "List<int>", True, None, reason="nullable generics raise"),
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
    "return_type",
    [
        "Task<IActionResult>",
        bug("IActionResult", reason="only generic return types are captured"),
        bug("void", reason="only generic return types are captured"),
        bug("int[]", reason="only generic return types are captured"),
    ],
)
def test_return_type(parse, return_type):
    (method,) = parse(f"public {return_type} A() {{}}").methods
    assert method.method_name == "A"
    assert method.return_type == return_type
