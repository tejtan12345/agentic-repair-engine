"""Static checks used before running candidate code."""
import ast
from collections import Counter
from pathlib import PurePosixPath


def related_files(files, ranked, limit=8):
    """Keep ranked seeds and add repository-local imports and reverse imports."""
    if len(ranked) < 2:
        return ranked[:limit]
    modules = {}
    for path in sorted(files):
        parts = list(PurePosixPath(path).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        for i in range(len(parts)):
            modules.setdefault(".".join(parts[i:]), set()).add(path)

    def imports(path):
        try:
            tree = ast.parse(files[path])
        except SyntaxError:
            return set()
        hits = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                names = [base, *(f"{base}.{alias.name}".strip(".") for alias in node.names)]
                if node.level:
                    parent = PurePosixPath(path).parts[:-node.level]
                    names = [".".join((*parent, name)).strip(".") for name in names]
            else:
                continue
            for name in names:
                matches = modules.get(name, set())
                if len(matches) == 1:
                    hits.update(matches)
        return hits - {path}

    seeds = ranked[:min(3, limit)]
    seed_set = set(seeds)
    neighbors = sorted(set.union(*(imports(path) for path in seeds)) - seed_set)
    callers = [path for path in ranked if path not in seed_set and imports(path) & seed_set]
    return list(dict.fromkeys([*seeds, *neighbors, *callers, *ranked]))[:limit]


def public_examples(test_source):
    """Read simple literal assert calls without executing test source."""
    examples = set()
    for node in ast.walk(ast.parse(test_source)):
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        statement = node.test
        if len(statement.ops) != 1 or not isinstance(statement.ops[0], ast.Eq):
            continue
        call = statement.left
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or len(call.args) != 1 or call.keywords:
            continue
        left, right = call.args[0], statement.comparators[0]
        if isinstance(left, ast.Constant) and isinstance(right, ast.Constant):
            examples.add((call.func.id, type(left.value), left.value, type(right.value), right.value))
    return examples


def suspicious_branches(original, candidate, examples):
    """Flag added direct input-equality branches returning a public fixture answer."""
    def branches(source):
        found = Counter()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return found
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            parameters = {arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args)}
            for branch in fn.body:
                if not isinstance(branch, ast.If) or not isinstance(branch.test, ast.Compare):
                    continue
                test = branch.test
                if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
                    continue
                left, right = test.left, test.comparators[0]
                if isinstance(left, ast.Constant):
                    left, right = right, left
                if not isinstance(left, ast.Name) or left.id not in parameters or not isinstance(right, ast.Constant):
                    continue
                if len(branch.body) != 1 or not isinstance(branch.body[0], ast.Return):
                    continue
                output = branch.body[0].value
                if isinstance(output, ast.Constant):
                    match = (fn.name, type(right.value), right.value, type(output.value), output.value)
                    if match in examples:
                        found[(fn.name, ast.dump(branch, include_attributes=False))] += 1
        return found

    return bool(branches(candidate) - branches(original))
