import pytest

from skelmis.route_mapper import file_to_conventional_routes, transform_ast_to_routes

DEFAULT = "{controller=Home}/{action=Index}/{id?}"
AREA = "{area:exists}/{controller=Home}/{action=Index}"


@pytest.mark.parametrize(
    "source, expected",
    [
        (
            'app.MapControllerRoute("default", "api/{controller}/{action}");',
            ["api/{controller}/{action}"],
        ),
        (
            'app.MapControllerRoute(pattern: "{controller}/{action}", name: "default");',
            ["{controller}/{action}"],
        ),
        ("app.MapDefaultControllerRoute();", [DEFAULT]),
        (
            """class Startup { void Configure() { app.UseEndpoints(endpoints => {
                endpoints.MapControllerRoute("a", "a/{controller}/{action}");
                endpoints.MapControllerRoute("b", "b/{controller}/{action}");
            }); } }""",
            ["a/{controller}/{action}", "b/{controller}/{action}"],
        ),
        ('app.MapControllerRoute("default", pattern);', []),
        ("app.MapControllers();", []),
    ],
)
def test_patterns_are_extracted(source, expected):
    assert file_to_conventional_routes(source) == expected


@pytest.mark.parametrize(
    "class_attrs, method_attrs, patterns, expected",
    [
        ("", "", [DEFAULT], ["/Foo/List/{id?}"]),
        ("", "[HttpGet]", ["/api/{controller}/{action}"], ["/api/Foo/List"]),
        ("", '[AcceptVerbs("GET")]', [DEFAULT], ["/Foo/List/{id?}"]),
        (
            "",
            "",
            ["a/{controller}/{action}", "b/{controller}/{action}"],
            ["/a/Foo/List", "/b/Foo/List"],
        ),
        # Area patterns only match controllers in an area, and the reverse
        ('[Area("Adm")]', "", [AREA, DEFAULT], ["/Adm/Foo/List"]),
        ("", "", [AREA, DEFAULT], ["/Foo/List/{id?}"]),
        # Attribute routes are not reachable through conventional ones
        ("", '[HttpGet("a")]', [DEFAULT], ["/a"]),
        ("", '[Route("a")]', [DEFAULT], ["/a"]),
        ("", '[AcceptVerbs("GET", Route = "a")]', [DEFAULT], ["/a"]),
        ('[Route("api")]', "[HttpGet]", [DEFAULT], ["api"]),
        ("[ApiController]", "[HttpGet]", [DEFAULT], []),
    ],
)
def test_accessible_urls(parse, class_attrs, method_attrs, patterns, expected):
    api_class = parse(f"{method_attrs} public int List() {{}}", attrs=class_attrs)
    (route,) = transform_ast_to_routes(api_class, patterns).routes
    assert route.accessible_at_urls == expected
