import ast
from typing import Dict, List, Tuple


def extract_boto3_clients(tree: ast.AST) -> Dict[str, str]:
    clients = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Call):
                if (
                    isinstance(node.value.func, ast.Attribute)
                    and node.value.func.attr == "client"
                ):
                    if isinstance(node.value.func.value, ast.Name):
                        if node.value.func.value.id == "boto3":
                            service_arg = node.value.args[0]
                            if isinstance(service_arg, ast.Constant):
                                service = service_arg.value
                                for target in node.targets:
                                    if isinstance(target, ast.Name):
                                        clients[target.id] = service
    return clients


def extract_api_calls(tree: ast.AST, clients: Dict[str, str]) -> List[Tuple[str, List[str]]]:
    calls = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name):
                    client_var = node.func.value.id
                    if client_var in clients:
                        service = clients[client_var]
                        method = node.func.attr
                        api_key = f"{service}.{method}"

                        kwargs = []
                        for kw in node.keywords:
                            kwargs.append(kw.arg)

                        calls.append((api_key, kwargs))

    return calls


def validate_code(code: str, aws_index: Dict, target_api: str = None):
    tree = ast.parse(code)
    clients = extract_boto3_clients(tree)
    calls = extract_api_calls(tree, clients)

    issues = []
    ok = True

    for api_key, kwargs in calls:
        if api_key not in aws_index:
            issues.append(f"Non-existent API: {api_key}")
            ok = False
            continue

        spec = aws_index[api_key]
        required = set(spec["required_params"])
        optional = set(spec["optional_params"])
        provided = set(kwargs)

        missing = required - provided
        if missing:
            issues.append(f"Missing required params for {api_key}: {missing}")
            ok = False

        invalid = provided - required - optional
        if invalid:
            issues.append(f"Invalid params for {api_key}: {invalid}")
            ok = False

    if target_api:
        if not any(api_key == target_api for api_key, _ in calls):
            issues.append(f"Target API {target_api} not called")
            ok = False

    return ok, calls, issues