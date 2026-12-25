import json

import pytest

from skelmis.route_mapper import rules


def test_implicit_routes_are_collected_across_classes(route_map):
    first = route_map("public int A() {} [HttpGet] public int B() {}")
    second = route_map("public int C() {}")

    result = rules.get_implicit_routes(first, second)

    assert [route.method_name for route in result.implicit_routes] == ["A", "C"]


def test_routes_are_grouped_by_authorisation(route_map):
    open_class = route_map("public int Open() {}")
    gated_class = route_map(
        """
        [AllowAnonymous] public int Anon() {}
        public int Inherits() {}
        [Authorize("P")] public int Both() {}
        [Authorize("C")] public int SamePolicy() {}
        """,
        attrs='[Authorize("C")]',
    )

    result = rules.get_routes_group_by_authz(open_class, gated_class)

    groups = {
        (group.requires_authentication, frozenset(group.applied_policies)): (
            group.affected_method_names
        )
        for group in result.routes
    }
    assert groups == {
        (False, frozenset()): ["FooController:Anon", "FooController:Open"],
        (True, frozenset({"C"})): ["FooController:Inherits", "FooController:SamePolicy"],
        (True, frozenset({"P", "C"})): ["FooController:Both"],
    }


def test_authentication_without_a_policy_is_its_own_group(route_map):
    api_class = route_map("[Authorize] public int A() {} public int B() {}")

    result = rules.get_routes_group_by_authz(api_class)

    assert [(g.requires_authentication, g.applied_policies) for g in result.routes] == [
        (True, []),
        (False, []),
    ]


@pytest.mark.xfail(reason="inherited policies are appended to the route's own list")
def test_grouping_does_not_modify_its_input(route_map):
    api_class = route_map('[Authorize("P")] public int A() {}', attrs='[Authorize("C")]')
    before = api_class.as_dict()

    rules.get_routes_group_by_authz(api_class)

    assert api_class.as_dict() == before


@pytest.mark.parametrize("rule", [rules.get_implicit_routes, rules.get_routes_group_by_authz])
def test_rule_output_is_json_serialisable(route_map, rule):
    api_class = route_map('[Authorize("P")] public int A() {}')

    assert "FooController" in json.dumps(rule(api_class).as_dict())
