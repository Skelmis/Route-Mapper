import json
import sys
from pathlib import Path

from skelmis import route_mapper
from skelmis.route_mapper import rules


def main():
    # Run this from the folder containing Program.cs
    base_path: Path = Path.cwd()
    startup_files = [f for f in base_path.glob("*.cs") if f.name in ("Program.cs", "Startup.cs")]
    if not startup_files:
        sys.exit(f"No Program.cs or Startup.cs in {base_path}")

    conventional_routes: list[str] = []
    for file in startup_files:
        conventional_routes.extend(route_mapper.file_to_conventional_routes(file.read_text()))

    api_classes: list[route_mapper.transform.APIClass] = []
    output_folder: Path = Path("output")
    controllers_folder = output_folder / "controllers"
    rules_folder = output_folder / "rules"
    controllers_folder.mkdir(parents=True, exist_ok=True)
    rules_folder.mkdir(parents=True, exist_ok=True)

    # Read everything first, as a controller can inherit from a class in another file
    classes_per_file: dict[Path, list[route_mapper.ast.APIClass]] = {}
    for file in base_path.rglob("*.cs"):
        try:
            classes_per_file[file] = route_mapper.file_to_classes(file.read_text())
        except:
            print(f"Error while working on file {file}, skipping", file=sys.stderr)

    for file, controllers in route_mapper.get_controllers(classes_per_file).items():
        try:
            route_classes: list[route_mapper.transform.APIClass] = [
                route_mapper.transform_ast_to_routes(api_class, conventional_routes)
                for api_class in controllers
            ]
        except:
            print(f"Error while working on file {file}, skipping", file=sys.stderr)
            continue

        api_classes.extend(route_classes)
        # Areas can reuse controller names, so keep the folder in the file name
        output_name = ".".join(file.relative_to(base_path).parts)
        for route_class in route_classes:
            output_file = controllers_folder / f"{output_name}.{route_class.class_name}.json"
            with open(output_file, "w") as f:
                f.write(json.dumps(route_class.as_dict(), indent=4))

    implicit_routes: rules.ImplicitRoutes = rules.get_implicit_routes(*api_classes)
    with open(output_folder / "rules" / f"implicit_routes.json", "w") as f:
        f.write(json.dumps(implicit_routes.as_dict(), indent=4))

    policy_grouped_routes: rules.RoutesPerAuthorisationPolicy = rules.get_routes_group_by_authz(
        *api_classes
    )
    with open(output_folder / "rules" / f"policy_grouped_routes.json", "w") as f:
        f.write(json.dumps(policy_grouped_routes.as_dict(), indent=4))

    print("Done")


if __name__ == "__main__":
    main()
