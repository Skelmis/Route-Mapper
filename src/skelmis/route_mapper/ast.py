from __future__ import annotations

import dataclasses
import re
from collections import defaultdict
from collections.abc import Sequence
from modulefinder import replacePackageMap
from typing import Any

import code_ast
from code_ast import ASTVisitor, SourceCodeAST
from tree_sitter import Node

# Name = "GetWeatherForecast", as opposed to a positional argument
NAMED_ARGUMENT = re.compile(r"^\w+ = ")
# These have no auth or routes of their own
FRAMEWORK_CONTROLLERS = ("Controller", "ControllerBase")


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
class Method:
    method_name: str
    is_public_method: bool
    return_type: str
    is_override: bool = False
    arguments: list[Argument] = dataclasses.field(default_factory=list)
    attributes: list[Attribute] = dataclasses.field(default_factory=list)

    @property
    def has_route_attribute(self) -> bool:
        for attr in self.attributes:
            if attr.name == "Route":
                return True
        return False

    @property
    def has_http_attribute(self) -> bool:
        for attr in self.attributes:
            if attr.name.startswith("Http") or attr.name == "AcceptVerbs":
                return True
        return False

    def requires_authentication(self, parent_class: APIClass) -> bool:
        if parent_class.has_allow_anonymous_attribute or self.has_allow_anonymous_attribute:
            # This takes precedence
            return False

        return parent_class.has_authorize_attribute or self.has_authorize_attribute

    @property
    def has_allow_anonymous_attribute(self) -> bool:
        # Special attribute to bypass auth
        for attr in self.attributes:
            if attr.name == "AllowAnonymous":
                return True

        return False

    @property
    def has_authorize_attribute(self) -> bool:
        # Special attribute to bypass auth
        for attr in self.attributes:
            if attr.name == "Authorize":
                return True

        return False

    @property
    def is_non_action(self) -> bool:
        for attr in self.attributes:
            if attr.name == "NonAction":
                # 'Represents an attribute that is used to indicate
                # that a controller method is not an action method.'
                return True

        return False

    def get_authorization_polices(self, parent_class: APIClass) -> list[str]:
        if not self.requires_authentication(parent_class):
            return []

        policies: list[str] = []
        for attr in self.attributes:
            if attr.name == "Authorize" and attr.arguments is not None:
                policies.extend(attr.arguments)

        return policies

    def is_implicit_route(self) -> bool:
        if self.is_non_action:
            return False

        return (
            True
            if not self.has_route_attribute
            and not self.has_http_attribute
            and self.is_public_method
            else False
        )


@dataclasses.dataclass
class APIClass:
    class_name: str
    # With partial, other parts can hold routes and auth this part doesn't show
    modifiers: list[str] = dataclasses.field(default_factory=list)
    type_parameters: list[str] = dataclasses.field(default_factory=list)
    base_class: str | None = None
    base_type_arguments: list[str] = dataclasses.field(default_factory=list)
    # Anything inherited from this class is missing. Set by get_controllers
    unresolved_base_class: str | None = None
    attributes: list[Attribute] = dataclasses.field(default_factory=list)
    methods: list[Method] = dataclasses.field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @property
    def cleaned_class_name(self) -> str:
        return self.class_name.removesuffix("Controller")

    @property
    def area(self) -> str:
        for attr in self.attributes:
            if attr.name == "Area":
                return attr.arguments[0]

        return ""

    @property
    def requires_authentication(self) -> bool:
        if self.has_allow_anonymous_attribute:
            # This takes precedence
            return False

        return self.has_authorize_attribute

    @property
    def has_allow_anonymous_attribute(self) -> bool:
        # Special attribute to bypass auth
        for attr in self.attributes:
            if attr.name == "AllowAnonymous":
                return True

        return False

    @property
    def has_authorize_attribute(self) -> bool:
        # Special attribute to bypass auth
        for attr in self.attributes:
            if attr.name == "Authorize":
                return True

        return False

    def get_authorization_polices(self) -> list[str]:
        if self.has_allow_anonymous_attribute:
            return []

        policies: list[str] = []
        for attr in self.attributes:
            if attr.name == "Authorize" and attr.arguments is not None:
                policies.extend(attr.arguments)

        return policies

    def get_class_routes(self, *, replace: bool = True) -> list[str]:
        # A controller can have several [Route] attributes. Technically
        # the method derives the route if the parent doesnt set one. Also
        # depends on the routing attribute used like Route vs HTTPGet
        routes = [attr.arguments[0] for attr in self.attributes if attr.name == "Route"]
        if replace:
            routes = [
                url.replace("[controller]", self.cleaned_class_name).replace("[area]", self.area)
                for url in routes
            ]

        return routes

    def get_method_verbs(self, method: Method) -> list[str]:
        verbs: list[str] = []
        for attr in method.attributes:
            if attr.name == "AcceptVerbs":
                for item in attr.arguments:
                    if not NAMED_ARGUMENT.match(item):
                        verbs.append(item.upper())

                continue

            elif not attr.name.startswith("Http"):
                continue

            verbs.append(attr.name.removeprefix("Http").upper())

        return verbs

    def get_method_routes(self, method: Method) -> list[str]:
        templates: list[str] = []
        has_bare_verb = False
        for attr in method.attributes:
            arguments = attr.arguments or []
            if attr.name == "AcceptVerbs":
                # AcceptVerbs("GET", Route = "woah")
                found = [a.removeprefix("Route = ") for a in arguments if a.startswith("Route = ")]

            elif attr.name == "Route" or attr.name.startswith("Http"):
                # HttpGet(Name = "GetWeatherForecast") has no template
                found = [a for a in arguments[:1] if not NAMED_ARGUMENT.match(a)]

            else:
                continue

            templates.extend(found)
            if not found:
                has_bare_verb = True

        class_routes = self.get_class_routes()
        routes: list[str] = []
        for template in templates:
            if template.startswith(("/", "~/")):
                # Absolute, so ignores the class route
                routes.append(template.removeprefix("~"))

            else:
                for base in class_routes or [""]:
                    routes.append(f"{base}/{template}" if template else base or "/")

        if has_bare_verb and not method.has_route_attribute:
            # [HttpGet] is served from the class route. With a [Route]
            # on the method it only limits the verbs of that route
            routes.extend(class_routes)

        routes = [
            route.replace("[controller]", self.cleaned_class_name)
            .replace("[area]", self.area)
            .replace("[action]", method.method_name)
            for route in routes
        ]
        return list(dict.fromkeys(routes))

    def uses_conventional_routing(self, method: Method) -> bool:
        # Attribute routes opt out of conventional routing, and [ApiController] requires them
        if any(attr.name in ("Route", "ApiController") for attr in self.attributes):
            return False

        return not method.has_route_attribute and not any(
            (
                attr.name.startswith("Http")
                and attr.arguments
                and not NAMED_ARGUMENT.match(attr.arguments[0])
            )
            or (
                attr.name == "AcceptVerbs"
                and any(a.startswith("Route = ") for a in attr.arguments or [])
            )
            for attr in method.attributes
        )

    def get_conventional_routes(self, method: Method, patterns: Sequence[str]) -> list[str]:
        routes: list[str] = []
        for pattern in patterns:
            values = {"controller": self.cleaned_class_name, "action": method.method_name}
            if self.area:
                values["area"] = self.area

            # {controller=Home}, {action}, {area:exists}. Others such as {id?} are kept
            found = set(re.findall(r"{(controller|action|area)\b[^}]*}", pattern))
            if found != set(values):
                continue

            url = re.sub(r"{(controller|action|area)\b[^}]*}", lambda m: values[m[1]], pattern)
            routes.append("/" + url.removeprefix("/"))

        return routes


# noinspection PyMethodMayBeStatic
class RMAstWalker(ASTVisitor):
    def __init__(self):
        self.classes: list[APIClass] = []

    def visit(self, node: Node) -> bool | None:
        match node.type:
            case "class_declaration":
                self.classes.append(self.build_class(node))
                # Nested classes are never controllers
                return False

    def build_class(self, class_node: Node) -> APIClass:
        attached_attributes: list[Attribute] = []
        methods: list[Method] = []
        class_name: str | None = None
        modifiers: list[str] = []
        type_parameters: list[str] = []
        base_class: str | None = None
        base_type_arguments: list[str] = []
        for child in class_node.children:
            match child.type:
                case "attribute_list":
                    attached_attributes.extend(self.extract_attributes(child))
                case "modifier":
                    modifiers.append(child.text.decode())
                case "identifier":
                    class_name = child.text.decode()
                case "type_parameter_list":
                    type_parameters = [n.text.decode() for n in child.named_children]
                case "base_list":
                    base_class, base_type_arguments = self.extract_base_class(child)
                case "declaration_list":
                    for class_declaration in child.children:
                        match class_declaration.type:
                            case "method_declaration":
                                methods.append(self.build_class_methods(class_declaration))

        return APIClass(
            attributes=attached_attributes,
            methods=methods,
            class_name=class_name,
            modifiers=modifiers,
            type_parameters=type_parameters,
            base_class=base_class,
            base_type_arguments=base_type_arguments,
        )

    def extract_base_class(self, base_list_node: Node) -> tuple[str | None, list[str]]:
        # The base class always comes before any interfaces
        node = next(n for n in base_list_node.named_children if n.type != "comment")
        while (name_node := node.child_by_field_name("name")) is not None:
            # Namespace.BaseController
            node = name_node

        type_arguments: list[str] = []
        if node.type == "generic_name":
            # BaseController<Foo>
            node, arguments_node = node.named_children
            type_arguments = [n.text.decode() for n in arguments_node.named_children]

        name = node.text.decode()
        if re.match(r"I[A-Z]", name):
            # Only the naming convention tells an interface apart from a class
            return None, []

        return name, type_arguments

    def build_class_methods(self, method_node: Node) -> Method:
        attributes: list[Attribute] = []
        arguments: list[Argument] = []
        method_identifiers: list[str] = []
        return_type = method_node.child_by_field_name("returns").text.decode()
        method_name = method_node.child_by_field_name("name").text.decode()

        for node in method_node.children:
            match node.type:
                case "attribute_list":
                    attributes.extend(self.extract_attributes(node))
                case "modifier":
                    method_identifiers.append(node.children[0].text.decode())
                case "parameter_list":
                    for arg_node in node.named_children:
                        if arg_node.type == "parameter":
                            arguments.append(self.extract_argument(arg_node))

                    if node.child_by_field_name("type") is not None:
                        # A params argument has no node of its own, its parts are on the list
                        arguments.append(self.extract_argument(node))

        return Method(
            attributes=attributes,
            return_type=return_type,
            is_public_method="public" in method_identifiers,
            is_override="override" in method_identifiers,
            method_name=method_name,
            arguments=arguments,
        )

    def extract_argument(self, argument_node: Node) -> Argument:
        argument_default: str | None = None
        has_default_argument: bool = False
        attributes: list[Attribute] = []

        type_node = argument_node.child_by_field_name("type")
        name_node = argument_node.child_by_field_name("name")
        is_nullable: bool = type_node is not None and type_node.type == "nullable_type"
        if is_nullable:
            type_node = type_node.child_by_field_name("type")

        for node in argument_node.children:
            match node.type:
                case "attribute_list":
                    attributes.extend(self.extract_attributes(node))
                case "=":
                    # We work off expectations next is default
                    arg_default_node = node.next_named_sibling
                    argument_default = arg_default_node.text.decode()
                    has_default_argument = True

        return Argument(
            argument_type=type_node.text.decode() if type_node else None,
            argument_name=name_node.text.decode() if name_node else None,
            argument_default=argument_default,
            has_default_argument=has_default_argument,
            is_nullable=is_nullable,
            attributes=attributes,
        )

    def extract_attributes(self, attribute_node: Node) -> list[Attribute]:
        attributes: list[Attribute] = []
        for attribute in attribute_node.named_children:
            if attribute.type != "attribute":
                continue

            # Attributes can be written as Namespace.HttpGetAttribute or Foo<T>
            name = attribute.child_by_field_name("name").text.decode()
            name = name.split("<")[0].split(".")[-1].removesuffix("Attribute")
            args = [
                self.get_attribute_argument(argument)
                for child in attribute.named_children
                if child.type == "attribute_argument_list"
                for argument in child.named_children
                if argument.type == "attribute_argument"
            ]
            attributes.append(Attribute(name=name, arguments=args or None))

        return attributes

    def get_attribute_argument(self, argument_node: Node) -> str:
        value_node = argument_node.named_children[-1]
        if value_node.type.endswith("string_literal"):
            value = "".join(
                part.text.decode()
                for part in value_node.named_children
                if part.type.endswith(("_content", "escape_sequence"))
            )

        else:
            value = value_node.text.decode()

        if argument_node.children[1:] and argument_node.children[1].type == "=":
            # ErrorMessage = "Expected 1-10"
            # Policy = Policy.ManagementAccess
            return f"{argument_node.children[0].text.decode()} = {value}"

        return value


def inherit_attributes(
    own: list[Attribute], inherited: list[Attribute], route_names: tuple[str, ...]
) -> list[Attribute]:
    # Everything adds up, except that any route replaces all the inherited ones
    has_route = any(attr.name.startswith(route_names) for attr in own)
    return own + [
        attr for attr in inherited if not (has_route and attr.name.startswith(route_names))
    ]


def inherit_methods(
    own: list[Method], inherited: list[Method], has_unresolved_base: bool
) -> list[Method]:
    methods: list[Method] = []
    remaining = list(inherited)
    for method in own:
        if method.is_override:
            types = [arg.argument_type for arg in method.arguments]
            matches = [
                base
                for base in remaining
                if base.method_name == method.method_name and len(base.arguments) == len(types)
            ]
            # Types can differ when the base is generic, so they only decide between overloads
            matches.sort(key=lambda base: [arg.argument_type for arg in base.arguments] != types)
            if matches:
                remaining.remove(matches[0])
                method = dataclasses.replace(
                    method,
                    attributes=inherit_attributes(
                        method.attributes, matches[0].attributes, ("Route", "Http", "AcceptVerbs")
                    ),
                )

            elif not has_unresolved_base:
                # Overrides a method of the framework, which marks all of those as NonAction
                method = dataclasses.replace(
                    method, attributes=method.attributes + [Attribute("NonAction", None)]
                )

        methods.append(method)

    return methods + remaining


def is_controller(class_and_bases: list[APIClass]) -> bool:
    attributes = {attr.name for api_class in class_and_bases for attr in api_class.attributes}
    if "NonController" in attributes:
        return False

    names = [api_class.class_name for api_class in class_and_bases]
    # The last base may not be in the source, but can still be recognised by name
    names.append(class_and_bases[-1].base_class or "")
    return bool(attributes & {"ApiController", "Controller"}) or any(
        name.endswith(("Controller", "ControllerBase")) for name in names
    )


def get_controllers[File](
    classes_per_file: dict[File, list[APIClass]],
) -> dict[File, list[APIClass]]:
    """The controllers in each file, including what they inherit from classes in any of the files"""
    classes: dict[tuple[str, int], list[APIClass]] = defaultdict(list)
    for api_classes in classes_per_file.values():
        for api_class in api_classes:
            classes[(api_class.class_name, len(api_class.type_parameters))].append(api_class)

    controllers: dict[File, list[APIClass]] = {}
    for file, api_classes in classes_per_file.items():
        controllers[file] = []
        for api_class in api_classes:
            class_and_bases = [api_class]
            unresolved: str | None = None
            while (last := class_and_bases[-1]).base_class is not None:
                bases = [
                    base
                    for base in classes.get((last.base_class, len(last.base_type_arguments)), [])
                    # A class can share its name with the library class it extends
                    if all(base is not seen for seen in class_and_bases)
                ]
                if len(bases) != 1:
                    # Not in the source, or a guess between classes with the same name
                    if bases or last.base_class not in FRAMEWORK_CONTROLLERS:
                        unresolved = last.base_class

                    break

                class_and_bases.append(bases[0])

            if "abstract" in api_class.modifiers or not is_controller(class_and_bases):
                continue

            attributes: list[Attribute] = []
            methods: list[Method] = []
            for current in reversed(class_and_bases):
                attributes = inherit_attributes(current.attributes, attributes, ("Route",))
                methods = inherit_methods(current.methods, methods, unresolved is not None)

            controllers[file].append(
                dataclasses.replace(
                    api_class,
                    attributes=attributes,
                    methods=methods,
                    unresolved_base_class=unresolved,
                )
            )

    return controllers


def file_to_classes(file_content: str) -> list[APIClass]:
    """Every top level class in the file, for use with get_controllers"""
    source_ast: SourceCodeAST = code_ast.ast(file_content, lang="c_sharp")
    rm_ast_walker = RMAstWalker()
    rm_ast_walker.walk(source_ast.root_node())
    return rm_ast_walker.classes


def file_to_api_classes(file_content: str) -> list[APIClass]:
    """Every controller in the file. Only sees base classes that are in the same file"""
    return get_controllers({"": file_to_classes(file_content)})[""]


class ConventionalRouteWalker(ASTVisitor):
    def __init__(self):
        self.patterns: list[str] = []

    def visit(self, node: Node):
        if node.type != "invocation_expression":
            return

        method_name = node.child_by_field_name("function").text.decode().split(".")[-1]
        if method_name == "MapDefaultControllerRoute":
            self.patterns.append("{controller=Home}/{action=Index}/{id?}")
        elif method_name == "MapControllerRoute":
            arguments = node.child_by_field_name("arguments").named_children
            named = [a for a in arguments if a.text.decode().startswith("pattern:")]
            argument = named[0] if named else arguments[1]
            literal = argument.named_children[-1]
            if literal.type == "string_literal":
                self.patterns.append(literal.text.decode()[1:-1])


def file_to_conventional_routes(file_content: str) -> list[str]:
    """Extract conventional route patterns from Program.cs or Startup.cs"""
    source_ast: SourceCodeAST = code_ast.ast(file_content, lang="c_sharp")
    walker = ConventionalRouteWalker()
    walker.walk(source_ast.root_node())
    return walker.patterns
