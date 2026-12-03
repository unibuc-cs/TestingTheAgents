"""Check that the experimental refactors preserve evaluation and avoid unsafe function shapes."""

from scripts.analysis.sparse_batches import choose_faults, return_refactors
from traceeval.mutation.operators import replace_lines


def test_refactor_evaluates_once_and_preserves_return_identity(tmp_path):
    source = """def choose(flag, calls, value):
    if flag:
        return calls.append(1) or value
    return None
"""
    path = tmp_path / "sample.py"
    path.write_text(source)
    changes = return_refactors(tmp_path)
    assert len(changes) == 1
    kind, rel, first, old, new = changes[0]["edit"]
    assert kind == "lines"
    replace_lines(tmp_path, rel, first, old, new)
    before, after = {}, {}
    exec(source, before)
    exec(path.read_text(), after)
    for flag in (True, False):
        value, original_calls, changed_calls = object(), [], []
        assert before["choose"](flag, original_calls, value) is after["choose"](flag, changed_calls, value)
        assert original_calls == changed_calls == ([1] if flag else [])


def test_refactor_skips_introspection_nested_functions_and_generators(tmp_path):
    (tmp_path / "unsafe.py").write_text("""def local_state():
    return locals()
def generator():
    yield 1
    return 2
def outer():
    def inner():
        return 2
    return inner()
""")
    assert return_refactors(tmp_path) == []


def test_fault_sampling_is_deterministic_and_does_not_duplicate_members():
    import random

    pool = [f"g_{kind}_place_{i}" for kind in ("setting", "condnot", "tooldrop") for i in range(5)]
    first = choose_faults(pool, 9, random.Random(12))
    assert first == choose_faults(pool, 9, random.Random(12))
    assert len(first) == len(set(first)) == 9
