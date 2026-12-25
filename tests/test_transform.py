import pytest


@pytest.mark.parametrize(
    "class_attrs, method_attrs, expected",
    [
        # Template on the verb or on [Route]
        ('[Route("api")]', '[HttpGet("a")]', ["api/a"]),
        ('[Route("api")]', '[HttpGet("a", Name = "B")]', ["api/a"]),
        ('[Route("api")]', '[HttpGet] [Route("a")]', ["api/a"]),
        ('[Route("api")]', '[HttpGet("{id:int}")]', ["api/{id:int}"]),
        ('[Route("api")]', '[HttpGet("a")] [HttpPost("b")]', ["api/a", "api/b"]),
        # Absolute templates ignore the class route
        ('[Route("api")]', '[HttpGet("/a")]', ["/a"]),
        # Token replacement
        ('[Route("api/[controller]")]', '[HttpGet("a")]', ["api/Foo/a"]),
        ('[Area("Adm")] [Route("[area]/[controller]")]', '[HttpGet("a")]', ["Adm/Foo/a"]),
        ('[Route("api")]', '[Route("[controller]/[action]")]', ["api/Foo/List"]),
        ('[Route("api/[action]")]', "[HttpGet]", ["api/List"]),
        ('[Route("api/[action]")]', '[HttpGet("a")]', ["api/List/a"]),
        ('[Route("api")]', "[HttpGet]", ["api"]),
        # Name is not a route template
        ('[Route("api")]', '[HttpGet(Name = "B")]', ["api"]),
        ('[Route("api/[action]")]', '[HttpGet(Name = "B")]', ["api/List"]),
        # No class route
        ("", '[HttpGet("a")]', ["/a"]),
        ("", "[HttpGet]", []),
        # AcceptVerbs
        ('[Route("/api/[action]")]', '[AcceptVerbs("GET")]', ["/api/List"]),
        # A bare verb next to a templated one still serves the class route
        ('[Route("api")]', '[HttpGet("a")] [HttpPost]', ["api/a", "api"]),
        ('[Route("v1")] [Route("v2")]', '[HttpGet("/a")]', ["/a"]),
        ('[Route("v1")] [Route("v2")]', "", ["v1", "v2"]),
        ('[Route("api")]', '[HttpGet("")]', ["api"]),
        # Implicit routes fall back to the class route
        ('[Route("api")]', "", ["api"]),
        ('[Route("api/[action]")]', "", ["api/List"]),
        (
            '[Route("api")]',
            '[HttpGet("~/a")]',
            ["/a"],
        ),
        (
            '[Route("v1")] [Route("v2")]',
            '[HttpGet("a")]',
            ["v1/a", "v2/a"],
        ),
        (
            '[Route("api")]',
            '[AcceptVerbs("GET")]',
            ["api"],
        ),
        (
            '[Route("/api")]',
            '[AcceptVerbs("GET", Route = "a")]',
            ["/api/a"],
        ),
    ],
)
def test_accessible_urls(route_map, class_attrs, method_attrs, expected):
    (route,) = route_map(f"{method_attrs} public int List() {{}}", attrs=class_attrs).routes
    assert route.accessible_at_urls == expected


@pytest.mark.parametrize(
    "attributes, expected",
    [
        ("[HttpGet]", ["GET"]),
        ("[HttpGet] [HttpDelete]", ["GET", "DELETE"]),
        ('[AcceptVerbs("get", "Post")]', ["GET", "POST"]),
        ('[Route("a")]', []),
        (
            '[AcceptVerbs("GET", Route = "a")]',
            ["GET"],
        ),
    ],
)
def test_http_verbs(route_map, attributes, expected):
    (route,) = route_map(f"{attributes} public int A() {{}}").routes
    assert route.supported_http_verbs == expected


@pytest.mark.parametrize(
    "attributes, expected",
    [
        ("", True),
        ("[Authorize]", True),
        ("[HttpGet]", False),
        ('[Route("a")]', False),
        ('[AcceptVerbs("GET")]', False),
    ],
)
def test_implicit_route_detection(route_map, attributes, expected):
    (route,) = route_map(f"{attributes} public int A() {{}}").routes
    assert route.is_implicit_route is expected


def test_methods_that_are_not_actions_are_skipped(route_map):
    api_class = route_map("""
        private int Hidden() {}
        [NonAction] public int Helper() {}
        public int Exposed() {}
        """)
    assert [route.method_name for route in api_class.routes] == ["Exposed"]


@pytest.mark.parametrize(
    "class_attrs, method_attrs, required, policies, inherited",
    [
        ("", "", False, [], []),
        ("[Authorize]", "", True, [], []),
        ("", "[Authorize]", True, [], []),
        ("", '[Authorize("P")]', True, ["P"], []),
        ('[Authorize("C")]', '[Authorize("P")]', True, ["P"], ["C"]),
        # AllowAnonymous beats Authorize, whichever level each is on
        ("[Authorize]", "[AllowAnonymous]", False, [], []),
        ("[AllowAnonymous]", '[Authorize("P")]', False, [], []),
        ("", '[AllowAnonymous] [Authorize("P")]', False, [], []),
        (
            "",
            '[Authorize(Policy = "P", Roles = "R")]',
            True,
            ["Policy = P", "Roles = R"],
            [],
        ),
    ],
)
def test_route_authorisation(route_map, class_attrs, method_attrs, required, policies, inherited):
    (route,) = route_map(f"{method_attrs} public int A() {{}}", attrs=class_attrs).routes
    assert route.requires_authentication is required
    assert route.authorisation_policies == policies
    assert route.inherited_authorisation_policies == inherited


@pytest.mark.parametrize(
    "modifiers, expected",
    [
        ("public", ["public"]),
        ("public sealed partial", ["public", "sealed", "partial"]),
        ("internal abstract", ["internal", "abstract"]),
        ("", []),
    ],
)
def test_class_modifiers(parse, route_map, modifiers, expected):
    assert parse(modifiers=modifiers).as_dict()["modifiers"] == expected
    assert route_map(modifiers=modifiers).as_dict()["modifiers"] == expected


def test_class_level_fields(route_map):
    api_class = route_map(attrs='[Authorize("P")] [Route("v1/[controller]")] [Route("v2")]')
    assert api_class.class_name == "FooController"
    assert api_class.base_api_route == ["v1/Foo", "v2"]
    assert api_class.base_api_route_raw == ["v1/[controller]", "v2"]
    assert api_class.requires_authentication is True
    assert api_class.authorisation_policies == ["P"]
