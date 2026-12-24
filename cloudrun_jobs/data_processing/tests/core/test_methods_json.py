import ast
import json
from pathlib import Path

SRC = Path(__file__).parents[2] / "src"
METHODS_JSON = SRC / "core" / "methods.json"
PUBLISHER = SRC / "methods" / "publisher.py"


def test_methods_json_matches_dispatch_publisher_cases():
    """methods.json lists exactly the METHODs dispatch_publisher handles, so each gets a job."""
    dispatch = next(
        node
        for node in ast.walk(ast.parse(PUBLISHER.read_text()))
        if isinstance(node, ast.FunctionDef) and node.name == "dispatch_publisher"
    )
    case_methods = {
        case.pattern.value.value
        for node in ast.walk(dispatch)
        if isinstance(node, ast.Match)
        for case in node.cases
        if isinstance(case.pattern, ast.MatchValue)
    }
    json_methods = set(json.loads(METHODS_JSON.read_text()))

    assert case_methods, "found no case arms in dispatch_publisher"
    assert json_methods == case_methods, {
        "missing_from_methods_json": sorted(case_methods - json_methods),
        "not_handled_by_dispatch_publisher": sorted(json_methods - case_methods),
    }
