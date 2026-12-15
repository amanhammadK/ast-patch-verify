# ast-patch-verify

AST-level Python patch verifier that detects unintended API breaks, signature drift, dropped decorators, mutable default regressions, narrowed type annotations, and newly added bare `except:` clauses between revisions.

Zero third-party runtime dependencies (Python 3.10+ stdlib only). Works directly on git revisions, staged changes, working trees, individual files, or directory trees, and outputs Markdown, JSON, or SARIF 2.1.0 for CI and GitHub Code Scanning.

## Architecture

```
  git revisions / files / directories
                 |
                 v
       +-------------------+
       |  AST Extractor    |  Parses base & head modules without executing code.
       |  (extractor.py)   |  Extracts public surface, __all__, signatures,
       +-------------------+  decorators, mutable defaults, bare excepts.
                 |
                 v
       +-------------------+     +-----------------------+
       |  AST Diff Engine  | <-> | Type Narrowing Engine |
       |  (analyzer.py)    |     | (typesys.py)          |
       +-------------------+     +-----------------------+
                 |               PEP 604 unions, Optional,
                 |               typing/ABC subtyping,
                 |               Literal & Callable rules
                 v
       +-------------------+
       |  Report Emitters  |  -> Markdown (PR summaries)
       |  (reporters.py)   |  -> JSON (automation / scripts)
       +-------------------+  -> SARIF 2.1.0 (GitHub Code Scanning)
```

## What It Detects

| Rule ID | Slug | Default Severity | Check |
| --- | --- | --- | --- |
| `APV001` | `symbol-removed` | error | Public function, class, or method removed (respects `__all__` and public dunders) |
| `APV002` | `symbol-renamed` | error | Public symbol likely renamed based on signature and AST structure similarity |
| `APV003` | `param-removed` | error | Named parameter, `*args`, or `**kwargs` removed from signature |
| `APV004` | `param-reordered` | error | Positional parameters reordered or shifted by an inserted positional parameter |
| `APV005` | `param-kind-changed` | error | Parameter kind narrowed (for example, positional-or-keyword to keyword-only or positional-only) |
| `APV006` | `param-added-required` | error | New parameter added without a default value |
| `APV007` | `param-default-removed` | error | Existing parameter lost its default value and became required |
| `APV008` | `async-changed` | error | Function or method switched between `def` and `async def` |
| `APV010` | `decorator-dropped` | error | Semantic decorator removed (`@property`, `@staticmethod`, `@classmethod`, `@abstractmethod`, `@dataclass`, `@contextmanager`, etc.) |
| `APV011` | `custom-decorator-dropped` | warning | Custom decorator removed from a public function, method, or class |
| `APV020` | `mutable-default` | warning | Newly introduced mutable default argument (`[]`, `{}`, `set()`, `list()`, `dict()`, `deque()`, comprehensions) |
| `APV030` | `param-type-narrowed` | error | Parameter type annotation narrowed or changed incompatibly (for example, `int \| str` -> `int`, `Sequence[int]` -> `list[int]`, `Optional[str]` -> `str`) |
| `APV031` | `return-type-widened` | error | Return type annotation widened or changed incompatibly (for example, `str` -> `str \| None`, `list[int]` -> `Sequence[int]`) |
| `APV040` | `bare-except-added` | warning | Newly added bare `except:` handler in any scope |
| `APV099` | `syntax-error` | error | Python syntax error encountered while parsing base or head revision |

## Installation

```bash
pip install git+https://github.com/amanhammadK/ast-patch-verify.git
```

For local editable development:

```bash
git clone https://github.com/amanhammadK/ast-patch-verify.git
cd ast-patch-verify
pip install -e ".[dev]"
```

## Usage

### Verify changes between git revisions

```bash
# Compare HEAD~1 against HEAD
ast-patch-verify git HEAD~1 HEAD

# Compare main against current PR branch in CI
ast-patch-verify git origin/main HEAD --exclude "tests/*"

# Check staged changes before committing
ast-patch-verify git --staged

# Check uncommitted working tree changes against HEAD
ast-patch-verify git --worktree
```

### Compare files or directories directly

```bash
ast-patch-verify diff old/client.py new/client.py
ast-patch-verify diff v1_src/ v2_src/ --format json --fail-on warning
```

### Emit SARIF 2.1.0 for GitHub Code Scanning

```bash
ast-patch-verify git origin/main HEAD --format sarif --output results.sarif
```

### Sample Output

```markdown
## AST Patch Verification Report

- **Range:** `origin/main` -> `HEAD`
- **Files checked:** 3
- **Findings:** 3 (2 error(s), 1 warning(s), 0 info)

| Severity | Rule | Location | Symbol | Message |
| --- | --- | --- | --- | --- |
| error | `APV010` (decorator-dropped) | `src/client.py:18` | `Client.endpoint` | Dropped `@property` decorator from `Client.endpoint`. |
| error | `APV030` (param-type-narrowed) | `src/client.py:7` | `fetch` | Parameter `url` in `fetch` type narrowed from `str | bytes` to `str`. |
| warning | `APV020` (mutable-default) | `src/client.py:34` | `Client.configure` | Parameter `headers` in `Client.configure` introduces a mutable default `{}` (dict literal). |
```

## CLI Reference

### Subcommands

| Subcommand | Description |
| --- | --- |
| `ast-patch-verify git [base_ref] [head_ref]` | Compare changed `.py` files across git revisions, `--staged`, or `--worktree`. |
| `ast-patch-verify diff <old_path> <new_path>` | Compare two Python files or two directories directly. |
| `ast-patch-verify rules` | Print all built-in verification rules as Markdown or JSON. |

### Flags

| Flag | Applies To | Default | Description |
| --- | --- | --- | --- |
| `-f, --format {markdown,json,sarif}` | `git`, `diff` | `markdown` | Output report format (`rules` supports `markdown` or `json`). |
| `--fail-on {error,warning,info,none}` | `git`, `diff` | `error` | Exit with code `1` if any finding meets or exceeds this severity. |
| `--include-private` | `git`, `diff` | `false` | Check `_private` functions, methods, and classes. |
| `--ignore RULE` | `git`, `diff` | none | Ignore rule ID or slug (repeatable or comma-separated). |
| `--include GLOB` | `git`, `diff` | none | Only analyze files matching POSIX glob pattern (repeatable). |
| `--exclude GLOB` | `git`, `diff` | none | Skip files matching POSIX glob pattern (repeatable). |
| `-o, --output PATH` | `git`, `diff` | stdout | Write formatted report to a file path. |
| `--repo PATH` | `git` | `.` | Path to the target git repository. |
| `--staged` | `git` | `false` | Compare `base_ref` (default `HEAD`) against staged git index. |
| `--worktree` | `git` | `false` | Compare `base_ref` (default `HEAD`) against working tree files. |

### Exit Codes

- `0`: Verification passed (no findings met `--fail-on`).
- `1`: One or more findings met or exceeded `--fail-on`.
- `2`: Usage error, missing path, or git command failure.

## Python API

```python
from ast_patch_verify import format_markdown, verify_source

old_code = "def parse(data: str | bytes, strict: bool = True) -> dict:\n    return {}\n"
new_code = "def parse(data: str, strict: bool) -> dict | None:\n    return None\n"

report = verify_source(old_code, new_code, path="parser.py")
print(format_markdown(report))
```

## Development

```bash
ruff format --check src tests
ruff check src tests
pytest -q
```

## License

MIT License. See [LICENSE](LICENSE).
