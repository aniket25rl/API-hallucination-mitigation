# import ast
# import re
# from typing import Dict, List, Tuple, Optional


# def normalize_param_name(name: str) -> str:
#     """
#     Normalize a parameter name for approximate matching.
#     Examples:
#       RestApiId -> restapiid
#       rest_api_id -> restapiid
#       vpcLinkId -> vpclinkid
#     """
#     return re.sub(r"[^a-z0-9]", "", name.lower())


# def candidate_replacements(invalid_params: List[str], allowed_params: List[str]) -> Dict[str, str]:
#     """
#     Find deterministic replacements for invalid params using simple canonical rules.
#     Only return mappings that are unique and safe.
#     """
#     suggestions: Dict[str, str] = {}

#     allowed_by_norm: Dict[str, List[str]] = {}
#     for p in allowed_params:
#         key = normalize_param_name(p)
#         allowed_by_norm.setdefault(key, []).append(p)

#     for bad in invalid_params:
#         key = normalize_param_name(bad)
#         matches = allowed_by_norm.get(key, [])

#         # only accept unique match
#         if len(matches) == 1:
#             suggestions[bad] = matches[0]

#     return suggestions


# class KeywordRenamer(ast.NodeTransformer):
#     def __init__(self, mapping: Dict[str, str]):
#         self.mapping = mapping

#     def visit_Call(self, node: ast.Call):
#         self.generic_visit(node)
#         for kw in node.keywords:
#             if kw.arg in self.mapping:
#                 kw.arg = self.mapping[kw.arg]
#         return node


# def apply_keyword_replacements_to_code(full_code: str, mapping: Dict[str, str]) -> Optional[str]:
#     """
#     Parse Python code, rename keyword args deterministically, and unparse.
#     Returns None if parsing fails.
#     """
#     if not mapping:
#         return full_code

#     try:
#         tree = ast.parse(full_code)
#     except Exception:
#         return None

#     tree = KeywordRenamer(mapping).visit(tree)
#     ast.fix_missing_locations(tree)

#     try:
#         new_code = ast.unparse(tree)
#     except Exception:
#         return None

#     return new_code


import ast
import re
from typing import Dict, List, Optional

try:
    import astor
    HAS_ASTOR = True
except Exception:
    HAS_ASTOR = False


def normalize_param_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def candidate_replacements(invalid_params: List[str], allowed_params: List[str]) -> Dict[str, str]:
    suggestions: Dict[str, str] = {}

    allowed_by_norm: Dict[str, List[str]] = {}
    for p in allowed_params:
        key = normalize_param_name(p)
        allowed_by_norm.setdefault(key, []).append(p)

    for bad in invalid_params:
        key = normalize_param_name(bad)
        matches = allowed_by_norm.get(key, [])
        if len(matches) == 1:
            suggestions[bad] = matches[0]

    return suggestions


class KeywordRenamer(ast.NodeTransformer):
    def __init__(self, mapping: Dict[str, str]):
        self.mapping = mapping

    def visit_Call(self, node: ast.Call):
        self.generic_visit(node)
        for kw in node.keywords:
            if kw.arg in self.mapping:
                kw.arg = self.mapping[kw.arg]
        return node


def _to_source(tree: ast.AST) -> Optional[str]:
    if hasattr(ast, "unparse"):
        try:
            return ast.unparse(tree)
        except Exception:
            pass

    if HAS_ASTOR:
        try:
            return astor.to_source(tree)
        except Exception:
            pass

    return None


def apply_keyword_replacements_to_code(full_code: str, mapping: Dict[str, str]) -> Optional[str]:
    if not mapping:
        return full_code

    try:
        tree = ast.parse(full_code)
    except Exception:
        return None

    tree = KeywordRenamer(mapping).visit(tree)
    ast.fix_missing_locations(tree)

    return _to_source(tree)