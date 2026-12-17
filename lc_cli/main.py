from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import requests
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[1]

DIFFICULTY_DIRS = {
    "Easy": "1-easy",
    "Medium": "2-medium",
    "Hard": "3-hard",
}

LANG_EXTENSIONS = {
    "bash": "sh",
    "c": "c",
    "csharp": "cs",
    "cpp": "cpp",
    "dart": "dart",
    "elixir": "ex",
    "erlang": "erl",
    "golang": "go",
    "java": "java",
    "javascript": "js",
    "kotlin": "kt",
    "mssql": "sql",
    "mysql": "sql",
    "oraclesql": "sql",
    "php": "php",
    "postgresql": "sql",
    "python": "py",
    "python3": "py",
    "pythondata": "py",
    "racket": "rkt",
    "ruby": "rb",
    "rust": "rs",
    "scala": "scala",
    "swift": "swift",
    "typescript": "ts",
}

CONFIG_PATH = ROOT_DIR / "lc.json"
PROBLEM_TYPES = ("algorithms", "database", "javascript")

SOLUTION_FILE_RE = re.compile(r"^solution-[1-9]\d*\.[^.]+$")
PROBLEM_DIR_RE = re.compile(r"^(\d{4,})-")
STARTERS_FILE = "lc-starters.json"
PROBLEM_SLUG_RE = re.compile(r"^(?=.*[a-z])[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_SUPPORT_FILES = {"schema.py"}
SQL_SCHEMA_LANG_SLUGS = {"mysql", "mssql", "oraclesql", "postgresql"}
PANDAS_SCHEMA_LANG_SLUGS = {"pythondata"}

ANSI = {
    "bold": "1",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "cyan": "36",
}


class LcError(Exception):
    pass


@dataclass(frozen=True)
class ProblemRef:
    kind: Literal["id", "slug"]
    value: str

    @property
    def api_path(self) -> str:
        if self.kind == "id":
            return f"/api/problems/id/{self.value}"
        return f"/api/problems/{self.value}"


def styled(text: object, *styles: str, stream: Any = sys.stdout) -> str:
    value = str(text)
    if not getattr(stream, "isatty", lambda: False)():
        return value
    if "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb":
        return value
    codes = ";".join(ANSI[style] for style in styles)
    return f"\033[{codes}m{value}\033[0m"


def print_field(label: str, value: object, *, value_style: str | None = None) -> None:
    rendered = styled(value, value_style) if value_style else str(value)
    print(f"  {styled(f'{label:<9}', 'dim')} {rendered}")


def print_heading(text: str, *, color: str = "green") -> None:
    print(styled(text, "bold", color))


@dataclass(frozen=True)
class ApiClient:
    base_url: str
    api_key: str

    @classmethod
    def from_env(cls) -> "ApiClient":
        load_dotenv(ROOT_DIR / ".env")
        base_url = os.getenv("LEETCODE_API_BASE_URL")
        api_key = os.getenv("LEETCODE_API_KEY")
        if not base_url:
            raise LcError("LEETCODE_API_BASE_URL is missing. Add it to .env or your shell environment.")
        if not api_key:
            raise LcError("LEETCODE_API_KEY is missing. Add it to .env or your shell environment.")
        return cls(base_url=base_url.rstrip("/"), api_key=api_key)

    def get(self, path: str) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = requests.get(
                url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=20,
            )
        except requests.RequestException as exc:
            raise LcError(f"request failed for {path}: {exc}") from exc

        if response.ok:
            return response.json()

        try:
            payload = response.json()
            message = payload.get("error", {}).get("message") or response.text
            code = payload.get("error", {}).get("code")
        except ValueError:
            message = response.text
            code = None

        if code:
            raise LcError(f"{code}: {message}")
        raise LcError(f"HTTP {response.status_code}: {message}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lc", description="leetcode repo dx helpers")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="create a problem folder, README, and starter solution")
    add_parser.add_argument(
        "problem",
        type=parse_problem_ref,
        help="numeric leetcode frontend ID or problem slug",
    )
    add_parser.add_argument(
        "lang_slug",
        nargs="?",
        help="leetcode language slug; default: per problem type from lc.json",
    )
    add_parser.add_argument("--force-readme", action="store_true", help="regenerate README.md if it exists")
    add_parser.add_argument("--force-schema", action="store_true", help="regenerate schema.py support file if it exists")
    add_parser.add_argument("--no-open", action="store_true", help="do not open files in VS Code after writing")
    add_parser.set_defaults(func=add_problem)

    done_parser = subparsers.add_parser("done", help="stage and commit one completed problem")
    done_parser.add_argument(
        "problem_id",
        nargs="?",
        type=parse_problem_id,
        help="numeric leetcode frontend ID; default: the one problem folder with changes",
    )
    done_parser.add_argument("--message", "-m", help='commit message, default: "add q<id>"')
    push_group = done_parser.add_mutually_exclusive_group()
    push_group.add_argument("--push", action="store_true", help="push even when lc.json push_on_done is false")
    push_group.add_argument("--no-push", "-np", action="store_true", help="commit without pushing")
    done_parser.add_argument("--dry-run", action="store_true", help="show what would be committed without staging")
    done_parser.set_defaults(func=done_problem)

    return parser


def parse_problem_id(value: str) -> int:
    try:
        problem_id = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("problem ID must be an integer") from exc
    if problem_id <= 0:
        raise argparse.ArgumentTypeError("problem ID must be positive")
    return problem_id


def parse_problem_ref(value: str) -> ProblemRef:
    if value.isdecimal():
        problem_id = parse_problem_id(value)
        return ProblemRef(kind="id", value=str(problem_id))
    if PROBLEM_SLUG_RE.fullmatch(value):
        return ProblemRef(kind="slug", value=value)
    raise argparse.ArgumentTypeError(
        "problem must be a positive numeric ID or a lowercase slug using single hyphens"
    )


def add_problem(args: argparse.Namespace) -> int:
    client = ApiClient.from_env()
    problem = fetch_problem(client, args.problem)
    snippets = fetch_snippets(client, args.problem)
    if args.lang_slug:
        lang_slug, lang_note = args.lang_slug, ""
    else:
        reason, lang_slug = default_lang_slug(snippets)
        lang_note = f" ({reason})" if reason == "only option" else f" ({reason} default)"
    snippet = select_snippet(snippets, lang_slug)
    schemas = fetch_schemas(client, args.problem)

    extension = LANG_EXTENSIONS.get(lang_slug)
    if not extension:
        available_known = ", ".join(sorted(LANG_EXTENSIONS))
        raise LcError(
            f'langSlug "{lang_slug}" needs a file extension mapping. '
            f"Known mappings: {available_known}"
        )

    problem_dir = canonical_problem_dir(problem)
    problem_id = int(problem["id"])
    existing = find_existing_problem_dirs(problem_id)
    unexpected = [path for path in existing if path != problem_dir]
    if unexpected:
        paths = "\n".join(f"  - {path.relative_to(ROOT_DIR)}" for path in unexpected)
        raise LcError(
            "found existing folder(s) for this problem outside the canonical path:\n"
            f"{paths}\n"
            f"expected: {problem_dir.relative_to(ROOT_DIR)}\n"
            "not moving anything automatically."
        )

    if problem_dir.exists() and not problem_dir.is_dir():
        raise LcError(f"canonical path exists but is not a directory: {problem_dir}")

    problem_dir.mkdir(parents=True, exist_ok=True)

    readme_path = problem_dir / "README.md"
    wrote_readme = write_readme(readme_path, problem, force=args.force_readme)
    formatted_readme = wrote_readme and format_markdown(readme_path)
    schema_path = write_schema_file(problem_dir, schemas, lang_slug, force=args.force_schema)

    solution_path = next_solution_path(problem_dir, extension)
    solution_content = format_solution_content(snippet["code"], schemas, lang_slug)
    solution_path.write_text(solution_content, encoding="utf-8")
    record_starter(solution_path, solution_content)

    print_heading(f"created {problem['id']}. {problem['title']}")
    print_field("folder", problem_dir.relative_to(ROOT_DIR), value_style="cyan")
    print_field("lang", f"{lang_slug}{lang_note}")
    if wrote_readme:
        readme_status = "wrote README.md" + (" (formatted)" if formatted_readme else " (prettier failed, not formatted)")
    else:
        readme_status = "kept README.md"
    print_field(
        "readme",
        readme_status,
        value_style="green" if formatted_readme else "yellow",
    )
    if schema_path:
        print_field(
            "schema",
            f"{'wrote' if schema_path.wrote else 'kept'} {schema_path.path.name}",
            value_style="green" if schema_path.wrote else "yellow",
        )
    elif has_embedded_sql_schema(schemas, lang_slug):
        print_field("schema", f"embedded in {solution_path.name}", value_style="green")
    else:
        print_field("schema", "none", value_style="dim")
    print_field("solution", f"wrote {solution_path.name}", value_style="green")

    if not args.no_open:
        open_in_vscode(solution_path, readme_path)

    return 0


def done_problem(args: argparse.Namespace) -> int:
    if args.problem_id is None:
        problem_dir = detect_changed_problem_dir()
        problem_id = int(PROBLEM_DIR_RE.match(problem_dir.name).group(1))
    else:
        problem_id = args.problem_id
        problem_dir = resolve_local_problem_dir(problem_id)
    validate_done_problem_dir(problem_dir)
    reject_untouched_starters(problem_dir)

    message = args.message or f"add q{problem_id}"
    push = args.push or (not args.no_push and push_on_done())
    changed_paths = git_changed_paths(problem_dir)

    print_heading(f"finishing q{problem_id}", color="cyan")
    folder_note = " (detected)" if args.problem_id is None else ""
    print_field("folder", f"{problem_dir.relative_to(ROOT_DIR)}{folder_note}", value_style="cyan")

    if not changed_paths:
        print_field("status", "nothing to commit", value_style="yellow")
        return 0

    print(f"\n{styled('changes', 'bold')}")
    for path in changed_paths:
        print(f"  {styled(path, 'cyan')}")
    print_field("commit", message)
    print_field("push", "yes" if push else "no")

    outside_staged = git_staged_paths_outside(problem_dir)
    if outside_staged:
        print(f"\n{styled('note:', 'bold', 'yellow')} unrelated staged changes will be left untouched:")
        for path in outside_staged:
            print(f"  {styled(path, 'dim')}")

    if args.dry_run:
        print(f"\n{styled('dry run', 'bold', 'yellow')}  skipped git add and commit")
        return 0

    git_run(["add", "-A", "--", str(problem_dir.relative_to(ROOT_DIR))])

    if git_run(["diff", "--cached", "--quiet", "--", str(problem_dir.relative_to(ROOT_DIR))], check=False).returncode == 0:
        print_field("status", "nothing to commit", value_style="yellow")
        return 0

    git_run(["commit", "-m", message, "--", str(problem_dir.relative_to(ROOT_DIR))])
    forget_starters(problem_dir)
    print(f"\n{styled('committed', 'bold', 'green')}  {message}")

    if push:
        git_run(["push"])
        print(styled("pushed", "bold", "green"))

    return 0


def detect_changed_problem_dir() -> Path:
    result = git_run(
        ["status", "--porcelain", "-z", "--untracked-files=all", "--", *DIFFICULTY_DIRS.values()],
        capture=True,
    )
    entries = result.stdout.split("\0")
    dirs: set[Path] = set()
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            index += 1  # -z puts a rename's source path in the next entry
        parts = Path(entry[3:]).parts
        if len(parts) >= 4 and PROBLEM_DIR_RE.match(parts[2]):
            dirs.add(ROOT_DIR.joinpath(*parts[:3]))

    if len(dirs) == 1:
        return dirs.pop()
    if not dirs:
        raise LcError("no problem folder has changes; pass a problem ID")
    paths = "\n".join(f"  - {path.relative_to(ROOT_DIR)}" for path in sorted(dirs))
    raise LcError(f"several problem folders have changes; pass a problem ID:\n{paths}")


def starters_path() -> Path:
    # kept under .git so the record is never committed
    result = git_run(["rev-parse", "--git-path", STARTERS_FILE], capture=True)
    return ROOT_DIR / result.stdout.strip()


def load_starters() -> dict[str, str]:
    try:
        starters = json.loads(starters_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return starters if isinstance(starters, dict) else {}


def save_starters(starters: dict[str, str]) -> None:
    starters_path().write_text(json.dumps(starters, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def record_starter(solution_path: Path, content: str) -> None:
    starters = load_starters()
    starters[str(solution_path.relative_to(ROOT_DIR))] = content_hash(content)
    save_starters(starters)


def forget_starters(problem_dir: Path) -> None:
    prefix = f"{problem_dir.relative_to(ROOT_DIR)}/"
    starters = load_starters()
    kept = {path: digest for path, digest in starters.items() if not path.startswith(prefix)}
    if len(kept) != len(starters):
        save_starters(kept)


def reject_untouched_starters(problem_dir: Path) -> None:
    starters = load_starters()
    untouched = []
    for path in sorted(problem_dir.iterdir()):
        digest = starters.get(str(path.relative_to(ROOT_DIR)))
        if digest and path.is_file() and content_hash(path.read_text(encoding="utf-8")) == digest:
            untouched.append(path.name)
    if untouched:
        names = ", ".join(untouched)
        raise LcError(f"{names} is still the untouched starter from lc add; write your solution or delete the file")


def push_on_done() -> bool:
    value = load_config().get("push_on_done", True)
    if not isinstance(value, bool):
        raise LcError(f'{CONFIG_PATH.name} "push_on_done" must be true or false')
    return value


def resolve_local_problem_dir(problem_id: int) -> Path:
    matches = find_existing_problem_dirs(problem_id)
    if not matches:
        raise LcError(
            f"q{problem_id} is not present locally. "
            "Run `uv run lc add <id-or-slug> <langSlug>` first."
        )
    if len(matches) > 1:
        paths = "\n".join(f"  - {path.relative_to(ROOT_DIR)}" for path in matches)
        raise LcError(f"multiple folders match q{problem_id}:\n{paths}")
    return matches[0]


def validate_done_problem_dir(problem_dir: Path) -> None:
    readme_path = problem_dir / "README.md"
    if not readme_path.is_file():
        raise LcError(f"{problem_dir.relative_to(ROOT_DIR)} is missing README.md")

    solution_paths = sorted(path for path in problem_dir.iterdir() if path.is_file() and SOLUTION_FILE_RE.match(path.name))
    if not solution_paths:
        raise LcError(
            f"{problem_dir.relative_to(ROOT_DIR)} has no solution files. "
            "Expected at least one file matching solution-*.*"
        )

    nonconvention_files = []
    for path in sorted(item for item in problem_dir.iterdir() if item.is_file()):
        if path.name == "README.md" or path.name in ALLOWED_SUPPORT_FILES or SOLUTION_FILE_RE.match(path.name):
            continue
        if is_git_ignored(path):
            continue
        nonconvention_files.append(path.name)

    if nonconvention_files:
        names = "\n".join(f"  - {name}" for name in nonconvention_files)
        raise LcError(f"folder has non-convention files that Git would track:\n{names}")


def git_changed_paths(problem_dir: Path) -> list[str]:
    result = git_run(["status", "--short", "--", str(problem_dir.relative_to(ROOT_DIR))], capture=True)
    return [line for line in result.stdout.splitlines() if line.strip()]


def git_staged_paths_outside(problem_dir: Path) -> list[str]:
    result = git_run(["diff", "--cached", "--name-only"], capture=True)
    prefix = f"{problem_dir.relative_to(ROOT_DIR)}/"
    return [path for path in result.stdout.splitlines() if path and path != str(problem_dir.relative_to(ROOT_DIR)) and not path.startswith(prefix)]


def is_git_ignored(path: Path) -> bool:
    return git_run(["check-ignore", "-q", "--", str(path.relative_to(ROOT_DIR))], check=False).returncode == 0


def git_run(
    args: list[str],
    *,
    capture: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT_DIR,
        text=True,
        capture_output=capture,
        check=False,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        command = "git " + " ".join(args)
        if detail:
            raise LcError(f"{command} failed: {detail}")
        raise LcError(f"{command} failed with exit code {result.returncode}")
    return result


def fetch_problem(client: ApiClient, problem_ref: ProblemRef) -> dict[str, Any]:
    payload = client.get(problem_ref.api_path)
    problem = payload.get("problem")
    if not problem:
        raise LcError(f'problem "{problem_ref.value}" was not found')
    return problem


def fetch_snippets(client: ApiClient, problem_ref: ProblemRef) -> list[dict[str, Any]]:
    payload = client.get(f"{problem_ref.api_path}/code-snippets")
    snippets = payload.get("code_snippets")
    if not isinstance(snippets, list):
        raise LcError(f'code snippet response for problem "{problem_ref.value}" was malformed')
    return snippets


def fetch_schemas(client: ApiClient, problem_ref: ProblemRef) -> dict[str, list[str]]:
    payload = client.get(f"{problem_ref.api_path}/schemas")
    schemas = payload.get("schemas")
    if not isinstance(schemas, dict):
        raise LcError(f'schema response for problem "{problem_ref.value}" was malformed')

    mysql_schemas = schemas.get("mysql_schemas") or []
    data_schemas = schemas.get("data_schemas") or []
    if not isinstance(mysql_schemas, list) or not all(isinstance(item, str) for item in mysql_schemas):
        raise LcError(f'SQL schema response for problem "{problem_ref.value}" was malformed')
    if not isinstance(data_schemas, list) or not all(isinstance(item, str) for item in data_schemas):
        raise LcError(f'data schema response for problem "{problem_ref.value}" was malformed')
    return {"mysql_schemas": mysql_schemas, "data_schemas": data_schemas}


def problem_type(snippets: list[dict[str, Any]]) -> str:
    # leetcode exposes no category, but database and javascript problems ship distinctive snippet sets
    available = {snippet.get("langSlug") for snippet in snippets}
    if available & SQL_SCHEMA_LANG_SLUGS:
        return "database"
    if available and available <= {"javascript", "typescript"}:
        return "javascript"
    return "algorithms"


def load_config() -> dict[str, Any]:
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise LcError(f"{CONFIG_PATH.name} is missing; restore it") from exc
    except json.JSONDecodeError as exc:
        raise LcError(f"{CONFIG_PATH.name} is not valid JSON: {exc}") from exc
    if not isinstance(config, dict):
        raise LcError(f"{CONFIG_PATH.name} must be a JSON object")
    return config


def load_default_langs() -> dict[str, str]:
    default_langs = load_config().get("default_langs")
    if not isinstance(default_langs, dict) or not all(isinstance(v, str) for v in default_langs.values()):
        raise LcError(f'{CONFIG_PATH.name} needs a "default_langs" object mapping problem type to langSlug')
    unknown = sorted(set(default_langs) - set(PROBLEM_TYPES))
    if unknown:
        raise LcError(
            f"{CONFIG_PATH.name} has unknown problem type(s): {', '.join(unknown)}. "
            f"Known: {', '.join(PROBLEM_TYPES)}"
        )
    return default_langs


def default_lang_slug(snippets: list[dict[str, Any]]) -> tuple[str, str]:
    available = {snippet.get("langSlug") for snippet in snippets}
    if len(available) == 1:
        only = next(iter(available))
        if isinstance(only, str):
            return "only option", only
    kind = problem_type(snippets)
    lang_slug = load_default_langs().get(kind)
    if not lang_slug:
        raise LcError(f'{CONFIG_PATH.name} has no default for "{kind}" problems; add one or pass a langSlug')
    return kind, lang_slug


def select_snippet(snippets: list[dict[str, Any]], lang_slug: str) -> dict[str, Any]:
    for snippet in snippets:
        if snippet.get("langSlug") == lang_slug:
            code = snippet.get("code")
            if not isinstance(code, str) or not code.strip():
                raise LcError(f'langSlug "{lang_slug}" has an empty starter snippet')
            return snippet

    available = sorted(slug for slug in (s.get("langSlug") for s in snippets) if isinstance(slug, str))
    if available:
        raise LcError(
            f'problem does not support langSlug "{lang_slug}". '
            f"Available: {', '.join(available)}"
        )
    raise LcError("problem has no available code snippets")


def canonical_problem_dir(problem: dict[str, Any]) -> Path:
    problem_id = int(problem["id"])
    difficulty = problem.get("difficulty")
    difficulty_dir = DIFFICULTY_DIRS.get(difficulty)
    if not difficulty_dir:
        raise LcError(f'unknown difficulty "{difficulty}" for problem {problem_id}')

    slug = problem.get("slug")
    if not isinstance(slug, str) or not slug:
        raise LcError(f"problem {problem_id} is missing a slug")

    return ROOT_DIR / difficulty_dir / range_dir_for(problem_id) / f"{problem_id:04d}-{slug}"


def range_dir_for(problem_id: int) -> str:
    if problem_id < 500:
        return "0001-0499"
    start = (problem_id // 500) * 500
    end = start + 499
    return f"{start:04d}-{end:04d}"


def find_existing_problem_dirs(problem_id: int) -> list[Path]:
    prefix = f"{problem_id:04d}-"
    matches: list[Path] = []
    for difficulty_dir in DIFFICULTY_DIRS.values():
        root = ROOT_DIR / difficulty_dir
        if not root.exists():
            continue
        for range_path in root.iterdir():
            if not range_path.is_dir():
                continue
            matches.extend(path for path in range_path.glob(f"{prefix}*") if path.is_dir())
    return sorted(set(matches))


def write_readme(readme_path: Path, problem: dict[str, Any], force: bool) -> bool:
    if readme_path.exists() and not force:
        return False
    readme_path.write_text(format_readme(problem), encoding="utf-8")
    return True


@dataclass(frozen=True)
class WrittenSchema:
    path: Path
    wrote: bool


def write_schema_file(
    problem_dir: Path,
    schemas: dict[str, list[str]],
    lang_slug: str,
    *,
    force: bool,
) -> WrittenSchema | None:
    if lang_slug in PANDAS_SCHEMA_LANG_SLUGS:
        content = format_pandas_schema(schemas["data_schemas"])
        if not content:
            return None
        return write_support_file(problem_dir / "schema.py", content, force=force)

    return None


def write_support_file(path: Path, content: str, *, force: bool) -> WrittenSchema:
    if path.exists() and not force:
        return WrittenSchema(path=path, wrote=False)
    path.write_text(content, encoding="utf-8")
    return WrittenSchema(path=path, wrote=True)


def format_solution_content(snippet_code: str, schemas: dict[str, list[str]], lang_slug: str) -> str:
    snippet = snippet_code.rstrip()
    if lang_slug not in SQL_SCHEMA_LANG_SLUGS:
        return snippet + "\n"

    schema = format_sql_schema(schemas["mysql_schemas"])
    if not schema:
        return snippet + "\n"

    return f"-- Schema\n{schema}\n{snippet}\n"


def has_embedded_sql_schema(schemas: dict[str, list[str]], lang_slug: str) -> bool:
    return lang_slug in SQL_SCHEMA_LANG_SLUGS and bool(format_sql_schema(schemas["mysql_schemas"]))


def format_sql_schema(statements: list[str]) -> str | None:
    cleaned = [statement.strip().rstrip(";") for statement in statements if statement.strip()]
    if not cleaned:
        return None
    return ";\n".join(cleaned) + ";\n"


def format_pandas_schema(statements: list[str]) -> str | None:
    cleaned = [statement.strip() for statement in statements if statement.strip()]
    if not cleaned:
        return None
    return "import pandas as pd\n\n" + "\n\n".join(cleaned) + "\n"


def format_readme(problem: dict[str, Any]) -> str:
    lines = [
        f"# {problem['id']}. {problem['title']}",
        "",
        f"**Difficulty:** {problem['difficulty']}",
        "",
    ]

    tags = problem.get("tags") or []
    if tags:
        lines.extend([f"**Tags:** {', '.join(f'`{tag}`' for tag in tags)}", ""])

    if problem.get("is_premium"):
        lines.extend(["**Premium:** Yes", ""])

    lines.extend(["---", "", "## Description", ""])
    content_md = problem.get("content_md")
    if isinstance(content_md, str) and content_md.strip():
        lines.extend([content_md.strip(), ""])
    else:
        lines.extend(["_No description available from the LeetCode API._", ""])

    hints = problem.get("hints") or []
    if hints:
        lines.extend(["---", "", "## Hints", ""])
        for index, hint in enumerate(hints, start=1):
            lines.extend(
                [
                    "<details>",
                    f"<summary>Hint {index}</summary>",
                    "",
                    str(hint).strip(),
                    "</details>",
                    "",
                ]
            )

    return "\n".join(lines).rstrip() + "\n"


def format_markdown(path: Path) -> bool:
    prettier = ["prettier"] if shutil.which("prettier") else ["npx", "--yes", "prettier"]
    try:
        result = subprocess.run(
            [*prettier, "--write", "--log-level", "warn", str(path)],
            cwd=ROOT_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0


def next_solution_path(problem_dir: Path, extension: str) -> Path:
    index = 1
    while True:
        candidate = problem_dir / f"solution-{index}.{extension}"
        if not candidate.exists():
            return candidate
        index += 1


def open_in_vscode(solution_path: Path, readme_path: Path) -> None:
    try:
        subprocess.run(
            ["code", "--reuse-window", str(solution_path), str(readme_path)],
            cwd=ROOT_DIR,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        print(f"\n{styled('note:', 'bold', 'yellow')} vs code cli `code` was not found; skipped opening files.")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        raise SystemExit(args.func(args))
    except LcError as exc:
        print(f"{styled('error:', 'bold', 'red', stream=sys.stderr)} {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
