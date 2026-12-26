Route Mapper
---

A pentest tool aimed at making source code assisted C# testing a little better.

**Problem Statement**
> I got given a C# code base and the webapp doesn't expose Swagger info and the code base doesn't build. What routes exist with what auth, and are any juicy?

---

*Yes, I got nerd snipped into making a proper tool instead of using string manipulation + Regex.*

### Features

1. Reading of C# code via a Concrete Syntax Tree (CST) library. This means we have full access to C# specific context and don't rely on educated guesses or homebrew parsing.
2. Separation of CST, Routing and Rules. This means if you would like to you can read the raw method data, build rules off of our routing implementation or otherwise easily access the data you require.
3. Pre-built rules that provide real world value. The kind of things that result in high value findings within 15 minutes.

### Usage

The example provided below generates an `output` folder which contains two nested folders, `rules` and `controllers`.

The `controllers` folder contains a file per C# Controller found within source code. This provides generic information on routing but may be overwhelming on its own in larger code bases.

To this end the `rules` folder provides a file per rule. Rules provide a description of how to interpret the content as well as the results of the rule itself. These are more useful at a glance and provide the primary recommended starting point.

Install with: `pip install route-mapper` or `uv add route-mapper`

Copy the following file and run it from the folder containing `Program.cs` (or `Startup.cs`). It reads the default routes from there, then searches every `.cs` file in that folder and its subfolders for controllers.

```python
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
```

Once run this will generate the folders mentioned prior. Enjoy!

---


For an example of how to retrieve the raw results from the CST level, please refer to the below script.

```python
import json
import sys
from pathlib import Path

from skelmis import route_mapper


def main():
    base_path: Path = Path(
        "/path/to/controllers/folder"
    )
    output_folder: Path = Path("output")
    output_folder.mkdir(parents=True, exist_ok=True)
    for file in base_path.rglob("*.cs"):
        try:
            api_classes = route_mapper.file_to_api_classes(file.read_text())
        except:
            print(f"Error while working on file {file}, skipping", file=sys.stderr)
            continue

        for api_class in api_classes:
            with open(output_folder / f"{file.name}.{api_class.class_name}.json", "w") as f:
                f.write(json.dumps(api_class.as_dict(), indent=4))

    print("Done")


if __name__ == "__main__":
    main()
```

If run on the following example file:
```c#
using System.ComponentModel.DataAnnotations;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace WebApplication1.Controllers;

[ApiController]
[Route("/api/[controller]")]
public class WeatherForecastController : ControllerBase
{
    private static readonly string[] Summaries = new[]
    {
        "Freezing", "Bracing", "Chilly", "Cool", "Mild", "Warm", "Balmy", "Hot", "Sweltering", "Scorching"
    };

    private readonly ILogger<WeatherForecastController> _logger;

    public WeatherForecastController(ILogger<WeatherForecastController> logger)
    {
        _logger = logger;
    }

    [HttpGet(Name = "GetWeatherForecast"), AllowAnonymous]
    public IEnumerable<WeatherForecast> GetBase()
    {
        return Enumerable.Range(1, 5).Select(index => new WeatherForecast
            {
                Date = DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
                TemperatureC = Random.Shared.Next(-20, 55),
                Summary = Summaries[Random.Shared.Next(Summaries.Length)]
            })
            .ToArray();
    }
    
    [HttpGet]
    [Route("woah")]
    public IEnumerable<WeatherForecast> Get(int? max = 5)
    {
        return Enumerable.Range(1, max).Select(index => new WeatherForecast
            {
                Date = DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
                TemperatureC = Random.Shared.Next(-20, 55),
                Summary = Summaries[Random.Shared.Next(Summaries.Length)]
            })
            .ToArray();
    }    
    [HttpPost]
    [Authorize("ManagementAccess")]
    [Route("woah")]
    public IEnumerable<WeatherForecast> Post([FromBody] int? limit, [FromQuery][Range(1, 10, ErrorMessage = "Expected 1-10")] int page = 5)
    {
        return Enumerable.Range(1, 5).Select(index => new WeatherForecast
            {
                Date = DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
                TemperatureC = Random.Shared.Next(-20, 55),
                Summary = Summaries[Random.Shared.Next(Summaries.Length)]
            })
            .ToArray();
    }
    
    public IEnumerable<WeatherForecast> OopsItsPublic()
    {
        return Enumerable.Range(1, 5).Select(index => new WeatherForecast
            {
                Date = DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
                TemperatureC = Random.Shared.Next(-20, 55),
                Summary = Summaries[Random.Shared.Next(Summaries.Length)]
            })
            .ToArray();
    }
    
    private IEnumerable<WeatherForecast> PrivateMethod()
    {
        return Enumerable.Range(1, 5).Select(index => new WeatherForecast
            {
                Date = DateOnly.FromDateTime(DateTime.Now.AddDays(index)),
                TemperatureC = Random.Shared.Next(-20, 55),
                Summary = Summaries[Random.Shared.Next(Summaries.Length)]
            })
            .ToArray();
    }
}
```

The following file output is generated for at a glance review:
```json
{
    "class_name": "WeatherForecastController",
    "modifiers": [
        "public"
    ],
    "type_parameters": [],
    "base_class": "ControllerBase",
    "base_type_arguments": [],
    "unresolved_base_class": null,
    "attributes": [
        {
            "name": "ApiController",
            "arguments": null
        },
        {
            "name": "Route",
            "arguments": [
                "/api/[controller]"
            ]
        }
    ],
    "methods": [
        {
            "method_name": "GetBase",
            "is_public_method": true,
            "return_type": "IEnumerable<WeatherForecast>",
            "is_override": false,
            "arguments": [],
            "attributes": [
                {
                    "name": "HttpGet",
                    "arguments": [
                        "Name = GetWeatherForecast"
                    ]
                },
                {
                    "name": "AllowAnonymous",
                    "arguments": null
                }
            ]
        },
        {
            "method_name": "Get",
            "is_public_method": true,
            "return_type": "IEnumerable<WeatherForecast>",
            "is_override": false,
            "arguments": [
                {
                    "argument_type": "int",
                    "argument_name": "max",
                    "is_nullable": true,
                    "has_default_argument": true,
                    "argument_default": "5",
                    "attributes": []
                }
            ],
            "attributes": [
                {
                    "name": "HttpGet",
                    "arguments": null
                },
                {
                    "name": "Route",
                    "arguments": [
                        "woah"
                    ]
                }
            ]
        },
        {
            "method_name": "Post",
            "is_public_method": true,
            "return_type": "IEnumerable<WeatherForecast>",
            "is_override": false,
            "arguments": [
                {
                    "argument_type": "int",
                    "argument_name": "limit",
                    "is_nullable": true,
                    "has_default_argument": false,
                    "argument_default": null,
                    "attributes": [
                        {
                            "name": "FromBody",
                            "arguments": null
                        }
                    ]
                },
                {
                    "argument_type": "int",
                    "argument_name": "page",
                    "is_nullable": false,
                    "has_default_argument": true,
                    "argument_default": "5",
                    "attributes": [
                        {
                            "name": "FromQuery",
                            "arguments": null
                        },
                        {
                            "name": "Range",
                            "arguments": [
                                "1",
                                "10",
                                "ErrorMessage = Expected 1-10"
                            ]
                        }
                    ]
                }
            ],
            "attributes": [
                {
                    "name": "HttpPost",
                    "arguments": null
                },
                {
                    "name": "Authorize",
                    "arguments": [
                        "ManagementAccess"
                    ]
                },
                {
                    "name": "Route",
                    "arguments": [
                        "woah"
                    ]
                }
            ]
        },
        {
            "method_name": "OopsItsPublic",
            "is_public_method": true,
            "return_type": "IEnumerable<WeatherForecast>",
            "is_override": false,
            "arguments": [],
            "attributes": []
        },
        {
            "method_name": "PrivateMethod",
            "is_public_method": false,
            "return_type": "IEnumerable<WeatherForecast>",
            "is_override": false,
            "arguments": [],
            "attributes": []
        }
    ]
}
```


---

### Gotchas

- Everything is a string. It's in the source as `1`? Cool, now it's `"1"`. Types are hard and too complicated for this use-case.
- Inheritance only works for base classes in the folder being searched. If a base class is missing, or several classes share its name, nothing is inherited from it and `unresolved_base_class` in the controller's output names it. Routes on that controller can then be missing, or wrongly show as not needing authentication, so check them by hand. The files in the `rules` folder don't show this.
- `file_to_api_classes` only sees base classes in the same file. Use `file_to_classes` and `get_controllers`, as in the first script, to cover all files.
- Abstract controllers are left out, as they can't be reached. Their routes are listed under each controller that inherits from them.
- A class counts as a controller if its name ends in `Controller`, it has `[ApiController]` or `[Controller]`, or it inherits from a class like that. If the base class isn't in the folder being searched, its name has to end in `Controller` or `ControllerBase`.
- `partial` classes are not merged. Each part is reported by itself, using only the attributes, base class and modifiers written on that part. This means a route can show as not needing authentication when `[Authorize]` is on another part. Parts that don't look like a controller by themselves are missed. Check these by hand when `modifiers` contains `partial`.
- Default routes are only read from `MapControllerRoute` and `MapDefaultControllerRoute`, and the pattern must be a plain string containing `{controller}` and `{action}`. Other patterns are skipped without a warning. This includes patterns held in variables, `MapAreaControllerRoute`, `MapGroup` prefixes and custom conventions.