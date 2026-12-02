"""No SQL is built by joining text: values must go through %s placeholders.

The test reads the source of every repository (it does not run it) and looks for the usual ways to build
SQL with text: f-strings, .format(), the % operator and "+" on a string that has SQL in it.
The only allowed exception is IncidentRepository.search, whose pieces come from fixed lists
(see test_incident_repo.py for its tests).
"""
import ast
import re
from pathlib import Path

import pytest

REPOSITORIES = sorted((Path(__file__).resolve().parents[2] / "app" / "repositories").glob("*.py"))

SQL_WORDS = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE|ORDER BY|FROM|VALUES|LIKE)\b", re.IGNORECASE)

# (file, function) that may build SQL text, because it only uses fixed lists. Adding one here needs a reason.
ALLOWED = {("incident_repo.py", "search")}


def has_sql(node) -> bool:
    """True if the node is a text constant with a SQL word in it."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(SQL_WORDS.search(node.value))


def find_built_sql(source: str) -> list:
    """Returns (function, line, kind) for each place that builds SQL with text. Empty list = safe."""
    problems = []
    tree = ast.parse(source)
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.JoinedStr):
                # f-string: it is a problem if it has SQL words or inserts any value.
                text = "".join(part.value for part in node.values if isinstance(part, ast.Constant))
                if SQL_WORDS.search(text):
                    problems.append((function.name, node.lineno, "f-string"))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
                if has_sql(node.func.value):
                    problems.append((function.name, node.lineno, ".format()"))
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and has_sql(node.left):
                problems.append((function.name, node.lineno, "% operator"))
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                one_is_sql = has_sql(node.left) or has_sql(node.right)
                other_is_text = not (isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant))
                if one_is_sql and other_is_text:
                    problems.append((function.name, node.lineno, "+ concatenation"))
    return problems


@pytest.mark.parametrize("repository", REPOSITORIES, ids=lambda path: path.name)
def test_repositories_do_not_build_sql_with_text(repository):
    problems = find_built_sql(repository.read_text(encoding="utf-8"))

    not_allowed = [problem for problem in problems if (repository.name, problem[0]) not in ALLOWED]

    assert not_allowed == [], f"SQL built with text in {repository.name}: {not_allowed}"


def test_the_checker_finds_each_way_of_building_sql():
    # If the checker stopped finding these, the test above would pass without checking anything.
    bad = '''
def a(email): return f"SELECT * FROM user WHERE email = '{email}'"
def b(email): return "SELECT * FROM user WHERE email = '{}'".format(email)
def c(email): return "SELECT * FROM user WHERE email = '%s'" % email
def d(email): return "SELECT * FROM user WHERE email = '" + email + "'"
'''
    kinds = {kind for _, _, kind in find_built_sql(bad)}

    assert kinds == {"f-string", ".format()", "% operator", "+ concatenation"}


def test_the_checker_accepts_placeholders():
    good = '''
def a(cursor, email):
    cursor.execute("SELECT * FROM user WHERE email = %s", (email,))
def b():
    return "SELECT id, name " "FROM user " "WHERE id = %s"
'''
    assert find_built_sql(good) == []


def test_the_only_exception_is_still_needed():
    # If search stops building SQL text, the exception should be removed from ALLOWED.
    source = (REPOSITORIES[0].parent / "incident_repo.py").read_text(encoding="utf-8")

    assert {function for function, _, _ in find_built_sql(source)} == {"search"}
