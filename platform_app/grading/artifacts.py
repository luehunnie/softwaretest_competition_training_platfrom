import ast
import csv
import io
import json
import math
import re
import tokenize
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from urllib.parse import parse_qs, urlsplit

from .parsers import read_text

SCRIPT_EXTENSIONS = {
    "python_selenium": ".py", "java_junit": ".java", "jmeter": ".jmx", "loadrunner": ".c", "postman": ".json",
}
SELENIUM_TASKS = {
    "A7-01": (("FX-RETURN-FEE",), (105,)),
    "A7-02": (("FX-RETURN-ZERO",), (100,)),
    "A7-03": (("FX-WARN-LOW", "FX-WARN-EQ", "FX-WARN-HIGH"), (0, 1)),
    "A7-04": (("FX-PRICE",), (3, Decimal("23.40"))),
}
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
_ACTIONS = {"send_keys", "click", "find_element", "find_elements", "get_by_text", "execute_script"}
_SOURCE_COMMENTS = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_STOCK_WARNING = "findstockwarningcount"
_STOCK_VALUE = "getinoutstockcountmoney"
_WARNING_SAMPLES = {"FX-WARN-LOW", "FX-WARN-EQ", "FX-WARN-HIGH"}


def _call_name(call):
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _asserts_value(node):
    if isinstance(node, ast.Assert):
        if not isinstance(node.test, (ast.Compare, ast.BoolOp, ast.UnaryOp, ast.Call, ast.Attribute, ast.Subscript)):
            return False
        values = (node.test,)
    elif isinstance(node, ast.Call) and _call_name(node).lower().startswith(("assert", "check_equal")):
        values = (*node.args, *(argument.value for argument in node.keywords))
    else:
        return False
    return any(
        isinstance(part, (ast.Name, ast.Attribute, ast.Call, ast.Subscript))
        for value in values for part in ast.walk(value)
    )


def _python_modules(paths):
    modules, errors = {}, {}
    for path in paths:
        try:
            with tokenize.open(path) as stream:
                modules[path] = ast.parse(stream.read(), filename=path.name)
        except (SyntaxError, UnicodeError) as exc:
            errors[path] = str(exc)
    return modules, errors


def _reachable_nodes(root, functions, assignments):
    visited = set()
    pending = [root]
    while pending:
        scope = pending.pop()
        if scope in visited:
            continue
        visited.add(scope)
        for node in ast.walk(scope):
            yield node
            if isinstance(node, ast.Call):
                pending.extend(functions.get(_call_name(node), ()))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                pending.extend(assignments.get(node.id, ()))


def inspect_selenium(paths):
    modules, errors = _python_modules(paths)
    functions, assignments = defaultdict(list), defaultdict(list)
    selenium_imported = False
    roots = []
    for path, module in modules.items():
        body = [statement for statement in module.body if not isinstance(statement, (*_FUNCTION, ast.ClassDef))]
        roots.append((path, ast.Module(body=body, type_ignores=[])))
        for node in ast.walk(module):
            if isinstance(node, ast.Import):
                selenium_imported |= any(alias.name.split(".")[0] == "selenium" for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                selenium_imported |= (node.module or "").split(".")[0] == "selenium"
            elif isinstance(node, _FUNCTION):
                functions[node.name].append(node)
                roots.append((path, node))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and node.value is not None:
                        assignments[target.id].append(node.value)

    tasks = defaultdict(set)
    for path, scope in roots if selenium_imported else ():
        nodes = list(_reachable_nodes(scope, functions, assignments))
        if not any(_asserts_value(node) for node in nodes):
            continue
        if not any(isinstance(node, ast.Call) and _call_name(node) in _ACTIONS for node in nodes):
            continue
        constants = [node.value for node in nodes if isinstance(node, ast.Constant)]
        text = "\n".join(value.upper() for value in constants if isinstance(value, str))
        numbers = {Decimal(str(value)) for value in constants if type(value) is int or type(value) is float}
        numbers.update(Decimal(value) for value in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", text))
        for task, (samples, expected) in SELENIUM_TASKS.items():
            if all(
                sample in text or (
                    sample.startswith("FX-WARN-") and "FX-WARN-" in text and sample[8:] in text
                )
                for sample in samples
            ) and set(expected) <= numbers:
                tasks[task].add(path)
    return dict(tasks), errors


def _without_comments(source, keep_strings=False):
    return _SOURCE_COMMENTS.sub(
        lambda match: match[0] if keep_strings and match[0][0] in "\"'" else " ",
        source,
    )


def _java_inputs(source):
    values = {
        name: number for name, number in re.findall(r"\bint\s+(\w+)\s*=\s*(-?\d+)\s*;", source)
    }
    for inputs in re.findall(r"(?:\b(?:amount|of)\s*\(|\{)\s*([\w\s,-]+?)[)}]", source):
        supplied = [values.get(value.strip(), value.strip()) for value in inputs.split(",")]
        if len(supplied) >= 3 and all(re.fullmatch(r"-?\d+", value) for value in supplied[:3]):
            yield tuple(map(int, supplied[:3]))


def inspect_junit(paths):
    sources, errors = {}, {}
    for path in paths:
        try:
            source = read_text(path)
        except UnicodeError as exc:
            errors[path] = str(exc)
        else:
            sources[path] = re.sub(r"(?<=\d)_(?=\d)", "", _without_comments(source))
    implementation = [
        path for path, source in sources.items()
        if re.search(r"\bclass\s+SettlementRule\b", source)
        and re.search(r"\bint\s+amount\s*\(\s*int\s+\w+\s*,\s*int\s+\w+\s*,\s*int\s+\w+\s*\)", source)
        and all(re.search(pattern, source) for pattern in (
            r"\breturn\b", r"\b50000\b", r"\bIllegalArgumentException\b", r"\w\s*\*\s*\w|\.\s*multiply\s*\(",
            r"\b0?\.05\b|\b5\s*[%*/+]|\*\s*5\b|\b95\s*[%*/+]|\*\s*95\b",
        ))
    ]
    tests = {
        path: source for path, source in sources.items()
        if re.search(r"\borg\.junit\b", source)
        and re.search(r"@(?:org\.junit\.)?(?:Test|ParameterizedTest)\b", source)
        and re.search(r"\b(?:assert[A-Z]\w*|fail)\s*\(", source)
        and re.search(r"\bamount\s*\(", source)
    }
    inputs = {values for source in tests.values() for values in _java_inputs(source)}
    products = {quantity * price for quantity, price, _ in inputs}
    coverage = {
        "threshold": any(49990 <= gross < 50000 for gross in products) and 50000 in products,
        "rounding": any(gross >= 50000 and gross % 20 == 10 for gross in products),
        "zero_floor": any(quantity * price == discount for quantity, price, discount in inputs),
        "coupon": any(0 < discount < quantity * price for quantity, price, discount in inputs),
        "invalid_inputs": any(
            (not 1 <= quantity <= 100 or not 1 <= price <= 100000 or not 0 <= discount <= quantity * price)
            for quantity, price, discount in inputs
        ) and any("IllegalArgumentException" in source for source in tests.values()),
    }
    return {
        "implementation": implementation,
        "tests": list(tests),
        "test_methods": sum(len(re.findall(r"@(?:org\.junit\.)?(?:Test|ParameterizedTest)\b", s)) for s in tests.values()),
        "boundary_cases": sorted(name for name, covered in coverage.items() if covered),
        "errors": errors,
    }


def _jmeter_components(tree):
    children = list(tree)
    for node, subtree in zip(children[::2], children[1::2]):
        if node.get("enabled") != "false":
            yield node
            yield from _jmeter_components(subtree)


def inspect_jmeter(path: Path) -> dict:
    root = ET.parse(path).getroot()
    if root.tag != "jmeterTestPlan":
        raise ValueError("无效的 JMeter 测试计划")
    thread_groups, samplers, assertions = [], [], []
    session_header = False
    for node in _jmeter_components(root.find("hashTree")):
        kind = node.get("testclass", node.tag)
        properties = {prop.get("name"): prop.text for prop in node.iter() if prop.text and prop.get("name")}
        if kind.endswith("ThreadGroup"):
            thread_groups.append({
                "threads": properties.get("ThreadGroup.num_threads"),
                "ramp_up": properties.get("ThreadGroup.ramp_time"),
                "loops": properties.get("LoopController.loops"),
            })
        elif re.search(r"Sampler(?:Proxy)?$", kind):
            samplers.append({"method": properties.get("HTTPSampler.method"), "path": properties.get("HTTPSampler.path")})
        elif kind.endswith("Assertion"):
            assertions.append(kind)
        elif kind == "HeaderManager":
            session_header |= any(prop.text and prop.text.lower() == "x-access-token" for prop in node.iter())
    return {
        "thread_groups": thread_groups, "samplers": samplers, "assertions": assertions,
        "session_header": session_header,
    }


def inspect_jtl(path: Path) -> dict:
    text = read_text(path)
    if text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        if root.tag != "testResults":
            raise ValueError("无效的 JMeter 结果")
        rows = [
            (sample.attrib["t"], sample.attrib["s"], sample.findtext("java.net.URL", ""))
            for sample in root if sample.tag in {"sample", "httpSample"}
        ]
    else:
        reader = csv.DictReader(io.StringIO(text))
        if not {"elapsed", "success"} <= set(reader.fieldnames or ()):
            raise ValueError("JTL 缺少 elapsed 或 success 列")
        rows = [(row["elapsed"], row["success"], row.get("URL", "")) for row in reader]
    elapsed = sorted(int(time) for time, _, _ in rows)
    if any(success.lower() not in {"true", "false"} for _, success, _ in rows) or any(time < 0 for time in elapsed):
        raise ValueError("JTL 包含无效的耗时或成功状态")
    count = len(elapsed)
    errors = sum(success.lower() == "false" for _, success, _ in rows)
    samples = {
        (urlsplit(url).path.lower().rsplit("/", 1)[-1], material.upper())
        for _, _, url in rows if url
        for material in parse_qs(urlsplit(url).query).get("materialParam", ())
    }
    return {
        "sample_count": count,
        "p95_ms": elapsed[math.ceil(count * 0.95) - 1] if count else None,
        "error_rate": errors * 100 / count if count else None,
        "scenarios": [list(scenario) for scenario in sorted(samples)],
    }


def inspect_loadrunner(path: Path) -> dict:
    code = _without_comments(read_text(path), keep_strings=True)
    pattern = r"\blr_{}_transaction\s*\(\s*\"([^\"\n]+)\""
    transactions = set(re.findall(pattern.format("start"), code)) & set(re.findall(pattern.format("end"), code))
    requests = re.findall(r"\bweb_(?:url|custom_request|submit_data|submit_form)\s*\(\s*\"([^\"\n]+)\"", code)
    assertion = bool(re.search(
        r"\b(?:web_reg_find|web_find)\s*\(|\bHTTP_INFO_RETURN_CODE\b|\bLR_(?:FAIL|PASS)\b", code
    ))
    return {
        "transactions": sorted(transactions), "requests": requests, "response_checks": assertion,
        "stock_warning_request": _STOCK_WARNING in code.lower(),
    }


def _postman_tests(item):
    script = "\n".join(
        "\n".join(code) if isinstance(code, list) else code
        for event in item.get("event", ()) if event.get("listen") == "test"
        for code in (event.get("script", {}).get("exec", ""),)
    )
    return _without_comments(script, keep_strings=True)


def _postman_requests(container, inherited=""):
    tests = inherited + "\n" + _postman_tests(container)
    for item in container.get("item", ()):
        if "item" in item:
            yield from _postman_requests(item, tests)
        elif isinstance(item.get("request"), dict):
            yield item["request"], tests + "\n" + _postman_tests(item)


def inspect_postman(path: Path) -> dict:
    data = json.loads(read_text(path))
    if not isinstance(data, dict):
        return {}
    if "values" in data and ("_postman_variable_scope" in data or "name" in data):
        return {"environment_variables": sorted({
            entry["key"] for entry in data["values"] if entry.get("enabled", True) and entry.get("key")
        })}
    if "info" not in data or "item" not in data:
        return {}
    requests = list(_postman_requests(data))
    covered = set()
    asserted = 0
    status_checks = 0
    for request, tests in requests:
        url = request.get("url", "")
        if isinstance(url, dict):
            raw = url.get("raw", "") + " " + json.dumps((url.get("path"), url.get("query")))
        else:
            raw = url
        if not re.search(r"\b(?:pm\.(?:expect|assert)|tests\s*\[|pm\.response\.to\.)", tests):
            continue
        asserted += 1
        if request.get("method", "GET").upper() != "GET":
            continue
        if (
            re.search(r"\b(?:status\s*\(\s*200|response\.code|responseCode\.code|statusCode)\b", tests)
            and re.search(r"(?:\.\s*code\b|\[\s*['\"]code['\"]\s*\]|\bcode\s*:|\{\s*code\b)", tests)
        ):
            status_checks += 1
        else:
            continue
        if _STOCK_WARNING in raw.lower() and re.search(r"\b(total|rows)\b", tests):
            covered.update(sample for sample in _WARNING_SAMPLES if sample in raw.upper() and (
                sample != "FX-WARN-LOW" or re.search(r"\blowCritical\b", tests)
            ))
        if _STOCK_VALUE in raw.lower() and all(re.search(rf"\b{key}\b", tests) for key in ("totalStock", "totalCount")):
            if "FX-PRICE" in raw.upper():
                covered.add("FX-PRICE")
    return {
        "requests": len(requests), "asserted_requests": asserted, "status_checks": status_checks,
        "covered_samples": sorted(covered),
    }
