"""Generate a narrow Python protocol repair supported by existing class behavior."""
import ast
import re


def missing_length_candidate(files, issue):
    if not re.search(r"\b(?:implement|support)\s+`?__len__\b", issue, re.IGNORECASE):
        return None
    header = next((line for line in issue.splitlines() if line.strip()), "")
    candidates = []
    for path, source in files.items():
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            if not re.search(rf"\b{re.escape(cls.name)}\b", header):
                continue
            methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
            index = methods.get("__getitem__")
            if "__len__" in methods or index is None:
                continue
            indexed = {
                node.value.attr for node in ast.walk(index)
                if isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Attribute)
                and isinstance(node.value.value, ast.Name) and node.value.value.id == "self"
            }
            if len(indexed) > 1:
                measured = {
                    node.args[0].attr for node in ast.walk(cls)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "len" and len(node.args) == 1
                    and isinstance(node.args[0], ast.Attribute)
                    and isinstance(node.args[0].value, ast.Name) and node.args[0].value.id == "self"
                }
                indexed &= measured
            if len(indexed) != 1:
                continue
            field = next(iter(indexed))
            lines = source.splitlines(keepends=True)
            start = min([index.lineno, *(node.lineno for node in index.decorator_list)]) - 1
            indent = re.match(r"\s*", lines[start]).group()
            replacement = f"{indent}def __len__(self):\n{indent}    return len(self.{field})\n\n"
            candidates.append({path: "".join(lines[:start]) + replacement + "".join(lines[start:])})
    return candidates[0] if len(candidates) == 1 else None
