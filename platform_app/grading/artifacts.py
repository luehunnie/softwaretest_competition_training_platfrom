import ast
import csv
import io
import json
import math
import re
import tokenize
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from urllib.parse import parse_qs, urlsplit

from .parsers import read_text

SCRIPT_EXTENSIONS = {
    "python_selenium": ".py", "java_junit": ".java", "jmeter": ".jmx", "loadrunner": ".c", "postman": ".json",
}
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
_ACTIONS = {"send_keys", "click", "find_element", "find_elements", "get_by_text", "execute_script", "get"}
_SOURCE_COMMENTS = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_NUMBER = re.compile(r"(?<![a-z0-9.])-?\d+(?:\.\d+)?(?![a-z0-9.])", re.I)
_UNKNOWN = object()


def _call_name(call):
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _assertion_pairs(node):
    if isinstance(node, ast.Assert):
        for comparison in ast.walk(node.test):
            if isinstance(comparison, ast.Compare):
                operands = (comparison.left, *comparison.comparators)
                yield from (pair for op, pair in zip(comparison.ops, zip(operands, operands[1:]))
                            if isinstance(op, ast.Eq))
    elif isinstance(node, ast.Call) and _call_name(node).lower().startswith(("assertequal", "assert_equal", "check_equal")):
        if len(node.args) >= 2:
            yield node.args[:2]


def _python_modules(paths):
    modules, errors = {}, {}
    for path in paths:
        try:
            with tokenize.open(path) as stream:
                modules[path] = ast.parse(stream.read(), filename=path.name)
        except (SyntaxError, UnicodeError) as exc:
            errors[path] = str(exc)
    return modules, errors


def _python_value(node, values):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return values.get(node.id, _UNKNOWN)
    if isinstance(node, (ast.List, ast.Tuple)):
        return tuple(_python_value(item, values) for item in node.elts)
    if isinstance(node, ast.Call) and len(node.args) == 1:
        value = _python_value(node.args[0], values)
        if _call_name(node) in {"Decimal", "float", "str"}:
            return value
        if _call_name(node) == "int" and isinstance(value, (int, bool)):
            return int(value)
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        left, right = (_python_value(item, values) for item in (node.left, node.comparators[0]))
        if _UNKNOWN not in (left, right) and isinstance(node.ops[0], (ast.Is, ast.IsNot)):
            return (left is right) == isinstance(node.ops[0], ast.Is)
    return _UNKNOWN


def _assign_python_value(target, value, values):
    if isinstance(target, ast.Name):
        values[target.id] = value
    elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, tuple):
        for item, part in zip(target.elts, value):
            _assign_python_value(item, part, values)


def _selenium_nodes(nodes, functions, values, active=()):
    for node in nodes:
        if isinstance(node, (*_FUNCTION, ast.ClassDef)):
            continue
        yield node, values
        if isinstance(node, ast.For) and isinstance(items := _python_value(node.iter, values), tuple):
            yield from _selenium_nodes([node.iter], functions, values, active)
            for item in items:
                _assign_python_value(node.target, item, values)
                yield from _selenium_nodes(node.body, functions, values, active)
            continue
        if isinstance(node, ast.If) and isinstance(condition := _python_value(node.test, values), bool):
            yield from _selenium_nodes(node.body if condition else node.orelse, functions, values, active)
            continue
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in functions and name not in active:
                function = functions[name]
                names = [argument.arg for argument in (*function.args.posonlyargs, *function.args.args)]
                if names and names[0] in {"self", "cls"} and isinstance(node.func, ast.Attribute):
                    names = names[1:]
                arguments = {key: _python_value(arg, values) for key, arg in zip(names, node.args)}
                arguments.update({kw.arg: _python_value(kw.value, values) for kw in node.keywords})
                yield from _selenium_nodes(function.body, functions, {**values, **arguments}, (*active, name))
        yield from _selenium_nodes(ast.iter_child_nodes(node), functions, values, active)
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            for target in node.targets if isinstance(node, ast.Assign) else (node.target,):
                _assign_python_value(target, _python_value(node.value, values), values)


def _selenium_observations(nodes, sample_pages):
    samples, active_sample, page = defaultdict(Counter), None, None
    used_browser = False
    for node, values in nodes:
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in _ACTIONS:
                for argument in node.args:
                    value = _python_value(argument, values)
                    if isinstance(value, str):
                        if value in sample_pages:
                            active_sample = value
                        elif name == "get":
                            page = next((route for route in sample_pages.values() if value.rstrip("/").endswith(route)), page)
                used_browser = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in sample_pages.values():
            page = node.value
        if not used_browser or active_sample is None or page != sample_pages[active_sample]:
            continue
        for pair in _assertion_pairs(node):
            actual, expected = (_python_value(item, values) for item in pair)
            if expected is _UNKNOWN:
                actual, expected = expected, actual
            if actual is _UNKNOWN and type(expected) in {str, int, float}:
                samples[active_sample].update(Decimal(value) for value in _NUMBER.findall(str(expected)))
    return samples


def inspect_selenium(paths, spec):
    modules, errors = _python_modules(paths)
    tasks = spec["tasks"]
    sample_pages = {sample["sample_code"]: task["page"] for task in tasks for sample in task.get("samples", [task])}
    expectations = {}
    for task in tasks:
        if "samples" in task:
            expectations.update({
                sample["sample_code"]: Counter(
                    Decimal(str(sample[key])) for key in ("expected_total", "low_critical") if key in sample
                ) for sample in task["samples"]
            })
        else:
            expectations[task["sample_code"]] = Counter(Decimal(str(value)) for value in task["expected"].values())

    covered = defaultdict(set)
    for path, module in modules.items():
        nodes = list(ast.walk(module))
        if not any(
            (isinstance(node, ast.Import) and any(alias.name.split(".")[0] == "selenium" for alias in node.names))
            or (isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "selenium")
            for node in nodes
        ):
            continue
        functions = {node.name: node for node in nodes if isinstance(node, _FUNCTION)}
        globals_ = {}
        observations = _selenium_observations(_selenium_nodes(module.body, functions, globals_), sample_pages)
        for function in functions.values():
            observed = _selenium_observations(
                _selenium_nodes(function.body, functions, globals_.copy(), (function.name,)), sample_pages,
            )
            for code, counts in observed.items():
                observations[code] |= counts
        for code, counts in observations.items():
            if expectations[code] <= counts:
                covered[code].add(path)
    return {
        task["id"]: set().union(*(covered[sample["sample_code"]] for sample in samples))
        for task in tasks for samples in (task.get("samples", [task]),)
        if all(covered[sample["sample_code"]] for sample in samples)
    }, errors


def _without_comments(source, keep_strings=False):
    return _SOURCE_COMMENTS.sub(
        lambda match: match[0] if keep_strings and match[0][0] in "\"'" else " ",
        source,
    )


_JUNIT_TEST = re.compile(r"@(?:org\.junit\.)?(?:Test|ParameterizedTest)\b")


def _java_boundary(case, call, methods):
    arguments = re.escape(re.sub(r"\s+", "", case["arguments_java"]))
    invocation = rf"{call}\({arguments}\)"
    if "throws" in case:
        exception = re.escape(case["throws"]) + r"\.class"
        return any(
            re.search(rf"^@(?:org\.junit\.)?Test\(expected={exception}\).*{invocation}", method)
            or re.search(rf"\bassertThrows\({exception},\(\)->(?:\{{)?{invocation}", method)
            for method in methods
        )
    expected = case["expected"]
    literal = str(expected).lower() if isinstance(expected, bool) else rf"{expected}[lL]?"
    patterns = [rf"\bassertEquals\((?:{literal},{invocation}|{invocation},{literal})\)"]
    if isinstance(expected, bool):
        assertion = "assertTrue" if expected else "assertFalse"
        patterns.append(rf"\b{assertion}\({invocation}\)")
    return any(re.search(pattern, method) for method in methods for pattern in patterns)


def inspect_junit(paths, spec):
    sources, errors = {}, {}
    for path in paths:
        try:
            source = read_text(path)
        except UnicodeError as exc:
            errors[path] = str(exc)
        else:
            sources[path] = re.sub(r"(?<=\d)_(?=\d)", "", _without_comments(source))
    class_name, method_name = (re.escape(spec[key]) for key in ("class_name", "method_name"))
    signature = rf"\bstatic\s+{re.escape(spec['return_type'])}\s+{method_name}\s*\(\s*(.*?)\s*\)\s*\{{"
    parameter_types = [parameter["type"] for parameter in spec["parameters"]]
    exceptions = {case["throws"] for case in spec["boundary_cases"] if "throws" in case}
    implementation = []
    for path, source in sources.items():
        match = re.search(signature, source, re.S)
        if not match or not re.search(rf"\bclass\s+{class_name}\b", source):
            continue
        parameters = [parameter.strip().rsplit(maxsplit=1) for parameter in match[1].split(",")]
        body = source[match.end():]
        if (
            [re.sub(r"\s+", "", parameter[0].removeprefix("final ")) for parameter in parameters] == parameter_types
            and all(len(parameter) == 2 and re.search(rf"\b{re.escape(parameter[1])}\b", body) for parameter in parameters)
            and re.search(r"\breturn\b", body)
            and all(re.search(rf"\bthrow\s+new\s+{re.escape(exception)}\b", source) for exception in exceptions)
        ):
            implementation.append(path)
    tests = {
        path: source for path, source in sources.items()
        if re.search(r"\borg\.junit\b", source)
        and _JUNIT_TEST.search(source)
        and re.search(rf"\b{class_name}\s*\.\s*{method_name}\s*\(", source)
    }
    methods = [
        re.sub(r"\s+", "", chunk)
        for source in tests.values()
        for chunk in re.split(rf"(?={_JUNIT_TEST.pattern})", source)[1:]
    ]
    coverage = [case["id"] for case in spec["boundary_cases"]
                if _java_boundary(case, rf"\b{class_name}\.{method_name}", methods)]
    return {
        "implementation": implementation,
        "tests": list(tests),
        "test_methods": len(methods),
        "boundary_cases": coverage,
        "errors": errors,
    }


def _jmeter_children(tree):
    children = list(tree)
    return [(node, subtree) for node, subtree in zip(children[::2], children[1::2]) if node.get("enabled") != "false"]


def _jmeter_components(tree):
    for node, subtree in _jmeter_children(tree):
        yield node, subtree
        yield from _jmeter_components(subtree)


def _performance_samples(spec):
    return [spec[key] for key in ("control_sample", "slow_sample")]


def _matches_endpoint(method, path, query, spec):
    prefix = urlsplit(spec["base_url"]).path.rstrip("/")
    return (
        method.upper() == spec["method"]
        and path in {spec["path"], prefix + spec["path"]}
        and all(query.get(key) == [str(value)] for key, value in spec["query"].items())
        and not any(query.get(key) for key in spec.get("omit_query", ()))
    )


def _parameter_values(expression, variables):
    expression = variables.get(expression.removeprefix("${").removesuffix("}"), expression)
    if expression.startswith("${__groovy("):
        return {value.strip().strip("\"'") for value in re.split(r"\s*[?:]\s*", expression[:-2])[-2:]}
    return {expression}


def _jmeter_sample_codes(node, siblings, variables, spec, token_header):
    method = node.findtext("stringProp[@name='HTTPSampler.method']", "")
    url = urlsplit(node.findtext("stringProp[@name='HTTPSampler.path']", ""))
    query = parse_qs(url.query, keep_blank_values=True)
    query.update({
        arg.findtext("stringProp[@name='Argument.name']"): [arg.findtext("stringProp[@name='Argument.value']", "")]
        for arg in node.findall(".//elementProp[@elementType='HTTPArgument']")
    })
    if not _matches_endpoint(method, url.path, query, spec):
        return set()
    materials = _parameter_values(query.get("materialParam", [""])[0], variables)
    status = False
    body = {}
    headers = set()
    for child, _ in siblings:
        if child.tag == "HeaderManager":
            headers.update(
                prop.text.casefold() for prop in child.findall(".//stringProp[@name='Header.name']") if prop.text
            )
        elif child.tag == "ResponseAssertion":
            status |= (
                child.findtext("stringProp[@name='Assertion.test_field']") == "Assertion.response_code"
                and child.findtext("intProp[@name='Assertion.test_type']") in {"1", "2", "8", "16"}
                and str(spec["http_status"]) in {prop.text for prop in child.findall("collectionProp/stringProp")}
            )
        elif (
            child.tag == "JSONPathAssertion"
            and child.findtext("boolProp[@name='JSONVALIDATION']") == "true"
            and child.findtext("boolProp[@name='INVERT']") != "true"
        ):
            body[child.findtext("stringProp[@name='JSON_PATH']")] = child.findtext("stringProp[@name='EXPECTED_VALUE']", "")
    if not (token_header.casefold() in headers and status and body.get("$.code") == str(spec["code"])):
        return set()
    barcodes = _parameter_values(body.get("$.data.rows[0].barCode", ""), variables)
    return {
        sample["sample_code"] for sample in _performance_samples(spec)
        if sample["sample_code"] in materials & barcodes
        and body.get("$.data.total") == str(sample["expected_total"])
        and body.get("$.data.rows[0].lowCritical") in {str(sample["low_critical"]), rf"{sample['low_critical']}(?:\.0+)?"}
    }


def _jmeter_samplers(tree, scope=()):
    children = _jmeter_children(tree)
    scope += tuple(child for child in children if child[0].tag.endswith(("Assertion", "HeaderManager")))
    for node, subtree in children:
        if node.tag == "HTTPSamplerProxy":
            yield node, (*scope, *_jmeter_children(subtree))
        elif node.tag.endswith("Controller"):
            yield from _jmeter_samplers(subtree, scope)


def inspect_jmeter(path: Path, spec, token_header) -> dict:
    root = ET.parse(path).getroot()
    if root.tag != "jmeterTestPlan":
        raise ValueError("无效的 JMeter 测试计划")
    thread_groups, samplers, assertions = [], [], []
    tree = root.find("hashTree")
    if tree is None:
        raise ValueError("JMeter 测试计划缺少组件")
    components = list(_jmeter_components(tree))
    plan_scope = tuple(
        setting for node, subtree in components if node.tag == "TestPlan"
        for setting in _jmeter_children(subtree) if setting[0].tag.endswith(("Assertion", "HeaderManager"))
    )
    variables = {
        arg.findtext("stringProp[@name='Argument.name']"): arg.findtext("stringProp[@name='Argument.value']", "")
        for node, _ in components if node.tag == "TestPlan"
        for arg in node.findall(".//elementProp[@elementType='Argument']")
    }
    full_samples = set()
    replay_sample = spec["control_sample"]["sample_code"]
    replay_covered = False
    for node, subtree in components:
        kind = node.get("testclass", node.tag)
        properties = {prop.get("name"): prop.text for prop in node.iter() if prop.text and prop.get("name")}
        if kind.endswith("ThreadGroup"):
            settings = {
                "threads": properties.get("ThreadGroup.num_threads"),
                "ramp_up": properties.get("ThreadGroup.ramp_time"),
                "loops": properties.get("LoopController.loops"),
            }
            thread_groups.append(settings)
            threads, ramp_up, loops = (
                _parameter_values(settings[key] or "", variables) for key in ("threads", "ramp_up", "loops")
            )
            full_load = (
                str(spec["users"]) in threads and str(spec["ramp_up_seconds"]) in ramp_up
                and str(spec["iterations"]) in loops
            )
            replay = str(spec["replay_users"]) in threads and str(spec["replay_iterations"]) in loops
            for sampler, scope in _jmeter_samplers(subtree, plan_scope):
                samples = _jmeter_sample_codes(sampler, scope, variables, spec, token_header)
                if full_load:
                    full_samples.update(samples)
                replay_covered |= replay and replay_sample in samples
        elif re.search(r"Sampler(?:Proxy)?$", kind):
            samplers.append({"method": properties.get("HTTPSampler.method"), "path": properties.get("HTTPSampler.path")})
        elif kind.endswith("Assertion"):
            assertions.append(kind)
    return {
        "thread_groups": thread_groups, "samplers": samplers, "assertions": assertions,
        "matched": replay_covered and {sample["sample_code"] for sample in _performance_samples(spec)} <= full_samples,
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
    urls = {url for _, _, url in rows}
    samples = {
        (url.path.lower(), material.upper())
        for url in map(urlsplit, urls)
        for material in parse_qs(url.query).get("materialParam", ("",))
    }
    if samples == {("", "")}:
        samples.clear()
    return {
        "sample_count": count,
        "p95_ms": elapsed[math.ceil(count * 0.95) - 1] if count else None,
        "error_rate": errors * 100 / count if count else None,
        "scenarios": [list(scenario) for scenario in sorted(samples)],
    }


def inspect_loadrunner(path: Path, spec, token_header) -> dict:
    code = _without_comments(read_text(path), keep_strings=True)
    pattern = r"\blr_{}_transaction\s*\(\s*\"([^\"\n]+)\""
    transactions = set(re.findall(pattern.format("start"), code)) & set(re.findall(pattern.format("end"), code))
    source = re.sub(r'"\s*"', "", code)
    requests = []
    endpoint = False
    for kind, name, fields in re.findall(r'\bweb_(url|custom_request)\s*\(\s*"([^"]+)"(.*?);', source, re.S):
        requests.append(name)
        options = dict(re.findall(r'"(\w+)=([^"]*)"', fields))
        url = urlsplit(options.get("URL", ""))
        query = parse_qs(url.query, keep_blank_values=True)
        if not _matches_endpoint(options.get("Method", "GET" if kind == "url" else ""), url.path, query, spec):
            continue
        samples = _performance_samples(spec)
        parameter = re.fullmatch(r"\{(\w+)\}", query.get("materialParam", [""])[0])
        if parameter is None:
            continue
        for variable in re.findall(rf'\blr_save_string\s*\(\s*(\w+)\s*,\s*"{parameter[1]}"\s*\)', source):
            assignment = re.search(rf"\b{re.escape(variable)}\s*=\s*([^;]+);", source)
            if assignment and all(f'"{sample["sample_code"]}"' in assignment[1] for sample in samples):
                endpoint = True
    json_parameters = {
        field: param for param, field in re.findall(
            r'\bweb_reg_save_param_json\s*\(\s*"ParamName=(\w+)"\s*,\s*"QueryString=([^"]+)"', source
        )
    }
    comparisons = {
        param: Decimal(quoted or numeric) for param, quoted, numeric in re.findall(
            r'\b(?:strcmp|strtod)\s*\(\s*lr_eval_string\s*\(\s*"\{(\w+)\}"\s*\)\s*,'
            r'\s*(?:"(-?\d+(?:\.\d+)?)"\s*\)\s*==\s*0\b|NULL\s*\)\s*==\s*(-?\d+(?:\.\d+)?)(?![\d.]))',
            source,
        )
    }
    response_checks = (
        re.search(rf"\bweb_get_int_property\s*\(\s*HTTP_INFO_RETURN_CODE\s*\)\s*==\s*{spec['http_status']}\b", source)
        and comparisons.get(json_parameters.get("$.code")) == spec["code"]
        and all(comparisons.get(json_parameters.get("$.data.total")) == sample["expected_total"]
                for sample in _performance_samples(spec))
        and all(comparisons.get(json_parameters.get("$.data.rows[0].lowCritical")) == sample["low_critical"]
                for sample in _performance_samples(spec))
        and (barcode := json_parameters.get("$.data.rows[0].barCode"))
        and re.search(rf'\bstrcmp\s*\(\s*lr_eval_string\s*\(\s*"\{{{barcode}\}}"\s*\)\s*,[^)]+\)\s*==\s*0\b', source)
    )
    header = re.search(rf'\bweb_add_(?:auto_)?header\s*\(\s*"{re.escape(token_header)}"\s*,', source, re.I)
    return {
        "transactions": sorted(transactions), "requests": requests, "response_checks": bool(response_checks),
        "matched": bool(transactions and endpoint and header and response_checks),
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


_JS_LITERAL = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|-?\d+(?:\.\d+)?|true|false|null)"""


def _js_value(literal):
    if literal.startswith("'"):
        return literal[1:-1]
    return json.loads(literal, parse_int=Decimal, parse_float=Decimal)


def _postman_assertions(tests):
    tests = re.sub(r'''\[\s*(['"])(\w+)\1\s*\]''', r".\2", tests)
    body_names = set(re.findall(r"\b(\w+)\s*=\s*pm\.response\.json\s*\(\s*\)", tests))
    fields = {name: "" for name in body_names}
    fields["pm.response.json()"] = ""
    for names, parent, path in re.findall(r"\{([\w,\s]+)\}\s*=\s*(\w+)(\.[\w.]+)?", tests):
        if parent in fields:
            for name in names.split(","):
                name = name.strip()
                fields[name] = f"{fields[parent]}{path}.{name}"
    actual = r"[\w.$]+(?:\(\s*\))?(?:[\w.$]|\s*\[\s*\d+\s*\])*"
    assertions = defaultdict(set)
    for field, operation, literal in re.findall(
        rf"\bpm\.expect\s*\(\s*({actual})\s*\)\s*\.to\.(?:have\.|be\.)?(eql|equal|lengthOf|length)"
        rf"\s*\(\s*({_JS_LITERAL})\s*\)", tests,
    ):
        compact = re.sub(r"\s+", "", field)
        for alias, prefix in fields.items():
            if compact == alias or compact.startswith((alias + ".", alias + "[")):
                key = (prefix + compact[len(alias):]).lstrip(".")
                if operation in {"lengthOf", "length"}:
                    key += ".length"
                assertions[key].add(_js_value(literal))
                break
        if compact == "pm.response.code":
            assertions["http_status"].add(_js_value(literal))
    for status in re.findall(r"\bpm\.response\.to\.have\.status\s*\(\s*(\d+)\s*\)", tests):
        assertions["http_status"].add(Decimal(status))
    return assertions


def _postman_urls(url):
    raw = url if isinstance(url, str) else url.get("raw", "")
    if raw:
        parsed = urlsplit(re.sub(r"^\{\{[^}]+\}\}", "", raw))
        yield parsed.path, parse_qs(parsed.query, keep_blank_values=True)
    if isinstance(url, dict) and "path" in url:
        yield "/" + "/".join(url["path"]), {
            entry["key"]: [entry.get("value", "")] for entry in url.get("query", ()) if not entry.get("disabled")
        }


def inspect_postman(path: Path, spec) -> dict:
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
    asserted, status_checks = 0, 0
    for request, tests in requests:
        assertions = _postman_assertions(tests)
        if not assertions:
            continue
        asserted += 1
        if "http_status" in assertions and "code" in assertions:
            status_checks += 1
        urls = list(_postman_urls(request.get("url", "")))
        authenticated = any(
            header["key"].casefold() == spec["token_header"].casefold()
            and header.get("value") and not header.get("disabled")
            for header in request.get("header", ())
        )
        for target in spec["requests"]:
            endpoint = {**target, "base_url": spec["base_url"]}
            if (
                authenticated and urls
                and all(_matches_endpoint(request.get("method", ""), route, query, endpoint) for route, query in urls)
                and all(
                    assertions.get(field) == {Decimal(str(value)) if type(value) in {int, float} else value}
                    for field, value in target["assertions"].items()
                )
            ):
                covered.add(target["id"])
    return {
        "requests": len(requests), "asserted_requests": asserted, "status_checks": status_checks,
        "covered_requests": sorted(covered),
    }
