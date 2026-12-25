# AGENTS.md

Guidance for AI agents working on Route Mapper, a pentest tool that reads C# source code and reports which API routes
exist, what auth they have and which look worth testing. It is a Python library published to PyPI as `route-mapper`.

## Layout

| Path                                    | What it is                                                                 |
|-----------------------------------------|----------------------------------------------------------------------------|
| `src/skelmis/route_mapper/ast.py`       | Reads C# through a syntax tree into classes, methods and attributes        |
| `src/skelmis/route_mapper/transform.py` | Turns those into routes with URLs, verbs and auth                          |
| `src/skelmis/route_mapper/rules.py`     | Rules that pick out useful findings from the routes                        |
| `main.py`                               | The example script from the readme                                         |
| `tests/`                                | Mirrors the modules above                                                  |

## Commands

```
uv sync
uv run pytest
uv run black <changed files>
```

- Tests need no setup or services.
- Lines are 100 characters at most.
- `*.json` and `uv.lock` are in `.gitignore`, so a JSON test fixture would be left out of a commit without a warning.

## Working style

- Keep it simple. Make the smallest change that solves the problem, and don't add layers, options or files nobody asked
  for. Extend what exists before creating something alongside it.
- Understand what existing code achieves before replacing it. A slow or odd looking step may be there for a reason, so
  keep the outcome the same or say clearly what changes.
- Don't fix or reformat unrelated code in the same change.
- When asked a question, answer it. Don't change code unless asked to.
- Keep explanations short and in plain words. Lead with the answer.
- When showing code in chat, give the whole function ready to copy and paste, along with its file and any imports. No
  diffs and no `...` placeholders. If a change covers several files, offer one patch file containing everything.
- Say what you ran and what you couldn't. Never claim tests pass if you didn't run them.
- Don't commit or push unless asked. Never push a tag, as every `v*` tag publishes to PyPI.
- Ask before adding a dependency.
- Leave the version alone. It is in both `pyproject.toml` and `src/skelmis/route_mapper/__init__.py`.
- When finishing a change, give a changelog entry for it in your reply. Say whether the readme needs adding to and what
  is missing, but leave writing it to the maintainer.

## Code style

- Use clear, descriptive names, such as `get_routes_group_by_authz`. Helpers don't need a leading underscore.
- Put a blank line after the body of every `if`, `elif`, `else`, `try`, `except`, `finally`, `for`, `while` and `with`.
  That includes between the parts of one block, such as before an `except` or `else`:

  ```python
  for method in api_class.methods:
      if method.is_non_action:
          continue

      elif method.is_public_method:
          routes.append(build_route(method))

  return routes
  ```
- Comments are short and say why, not what.
- A comment about a block goes inside it, not above it:

  ```python
  if not method.is_public_method:
      # Google says routes must be public
      continue
  ```
- Docstrings are optional. When there is one, keep it to a line or two on what the caller needs to know.
- Type hint function signatures.

## Things to get right

**Structure**

- Keep reading C#, routing and rules separate. People use each layer on its own.
- Read C# from the syntax tree, not with regex or string searches over the source.
- Rules must not modify the routes they are given, as the same routes are passed to several rules.

**Output**

- Class names, field names and `as_dict()` output are used by other people's scripts. Say clearly when a change breaks
  them.
- Values stay as strings, as written in the source. If something can't be worked out, such as a constant defined in
  another file, keep its source text rather than dropping it.
- Follow what ASP.NET Core does, even where it is surprising. For example, `[AllowAnonymous]` beats `[Authorize]`.
- List anything the tool can't handle under Gotchas in the readme, so nobody mistakes a gap for a missing route.

**Client code**

- Never commit source code or output from a real assessment. Write made up C# for tests and examples.

## Tests

- Add tests for behaviour changes and bug fixes. Check that a new test fails without the change.
- Test with short C# snippets through the `parse` and `route_map` fixtures, not hand built objects or mocks.
- Mark a known bug with a strict `xfail` and a reason. Remove the marker in the change that fixes it.
- The C# and JSON examples in the readme are tested against each other, so change them together.
- Keep a fixture in its test file until a second file needs it, then move it to `conftest.py`.

## Commits and pull requests

- Use `type: what changed`, in lower case, as the history does. For example `fix: controllers not defining routes`.
- One topic per commit.
- Say in the pull request that AI was used, and for what.
