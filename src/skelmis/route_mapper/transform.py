import dataclasses
from collections.abc import Sequence
from typing import Any

from skelmis.route_mapper import ast


@dataclasses.dataclass
class Attribute:
    # [ApiController]
    # [Route("/api/[controller]")]
    # etc`s
    name: str
    arguments: list[str]


@dataclasses.dataclass
class Argument:
    argument_type: str
    argument_name: str
    is_nullable: bool
    has_default_argument: bool = False
    # Unless has_default_argument is True then ignore argument_default
    argument_default: str | None = None
    attributes: list[Attribute] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Route:
    controller: str
    method_name: str
    return_type: str
    is_implicit_route: bool
    supported_http_verbs: list[str]
    accessible_at_urls: list[str]
    requires_authentication: bool
    authorisation_policies: list[str]
    inherited_authorisation_policies: list[str]
    arguments: list[Argument] = dataclasses.field(default_factory=list)
    attributes: list[Attribute] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class APIClass:
    class_name: str
    base_api_route: list[str]
    base_api_route_raw: list[str]
    requires_authentication: bool
    authorisation_policies: list[str]
    # With partial, other parts can hold routes and auth this part doesn't show
    modifiers: list[str] = dataclasses.field(default_factory=list)
    # Any routes or auth inherited from this class are missing
    unresolved_base_class: str | None = None
    attributes: list[Attribute] = dataclasses.field(default_factory=list)
    routes: list[Route] = dataclasses.field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def transform_ast_to_routes(
    ast_api_class: ast.APIClass, conventional_routes: Sequence[str] = ()
) -> APIClass:
    routes: list[Route] = []
    authorisation_policies = ast_api_class.get_authorization_polices()
    for method in ast_api_class.methods:
        if not method.is_public_method:
            # Google says routes must be public
            continue

        elif method.is_non_action:
            # Explicitly not a route
            continue

        route = Route(
            attributes=method.attributes,
            return_type=method.return_type,
            method_name=method.method_name,
            arguments=method.arguments,
            is_implicit_route=method.is_implicit_route(),
            accessible_at_urls=ast_api_class.get_method_routes(method),
            supported_http_verbs=ast_api_class.get_method_verbs(method),
            requires_authentication=method.requires_authentication(ast_api_class),
            authorisation_policies=method.get_authorization_polices(ast_api_class),
            inherited_authorisation_policies=authorisation_policies,
            controller=ast_api_class.class_name,
        )

        if conventional_routes and ast_api_class.uses_conventional_routing(method):
            route.accessible_at_urls = ast_api_class.get_conventional_routes(
                method, conventional_routes
            )

        elif route.is_implicit_route:
            # Need to set how it is route-able
            # Without [action] it has to share with other routes
            # on the base controller route level, shame
            for class_base in ast_api_class.get_class_routes() or [""]:
                route.accessible_at_urls.append(class_base.replace("[action]", method.method_name))

        routes.append(route)

    return APIClass(
        attributes=ast_api_class.attributes,
        routes=routes,
        class_name=ast_api_class.class_name,
        modifiers=ast_api_class.modifiers,
        unresolved_base_class=ast_api_class.unresolved_base_class,
        base_api_route=ast_api_class.get_class_routes(),
        base_api_route_raw=ast_api_class.get_class_routes(replace=False),
        requires_authentication=ast_api_class.requires_authentication,
        authorisation_policies=authorisation_policies,
    )
