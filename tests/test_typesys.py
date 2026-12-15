from __future__ import annotations

import pytest

from ast_patch_verify import verify_source
from ast_patch_verify.typesys import check_param_type_change, check_return_type_change


@pytest.mark.parametrize(
    ("old_t", "new_t"),
    [
        ("int | str", "int"),
        ("Optional[str]", "str"),
        ("str | None", "str"),
        ("Union[int, str, float]", "int | str"),
        ("Any", "str"),
        ("object", "int"),
        ("Sequence[int]", "list[int]"),
        ("Iterable[str]", "list[str]"),
        ("Mapping[str, int]", "dict[str, int]"),
        ("float", "int"),
        ("Literal['a', 'b', 'c']", "Literal['a', 'b']"),
        ("str", "int"),
    ],
)
def test_param_type_narrowing_detected(old_t: str, new_t: str) -> None:
    reason = check_param_type_change(old_t, new_t)
    assert reason is not None


@pytest.mark.parametrize(
    ("old_t", "new_t"),
    [
        ("int", "int | str"),
        ("str", "Optional[str]"),
        ("list[int]", "Sequence[int]"),
        ("dict[str, int]", "Mapping[str, int]"),
        ("int", "float"),
        ("str", "Any"),
        ("Literal['a']", "Literal['a', 'b']"),
        ("Literal['a']", "str"),
        ("Optional[str]", "str | None"),
        ("typing.List[int]", "list[int]"),
        ("'int | str'", "int | str"),
    ],
)
def test_param_type_widening_or_equivalent_is_safe(old_t: str, new_t: str) -> None:
    assert check_param_type_change(old_t, new_t) is None


@pytest.mark.parametrize(
    ("old_t", "new_t"),
    [
        ("str", "str | None"),
        ("int", "int | str"),
        ("list[int]", "Sequence[int]"),
        ("dict[str, int]", "Mapping[str, int]"),
        ("str", "Any"),
        ("int", "str"),
    ],
)
def test_return_type_widening_or_incompatible_detected(old_t: str, new_t: str) -> None:
    reason = check_return_type_change(old_t, new_t)
    assert reason is not None


@pytest.mark.parametrize(
    ("old_t", "new_t"),
    [
        ("str | None", "str"),
        ("Sequence[int]", "list[int]"),
        ("Any", "dict[str, int]"),
        ("float", "int"),
        ("int | str", "int"),
    ],
)
def test_return_type_narrowing_is_safe(old_t: str, new_t: str) -> None:
    assert check_return_type_change(old_t, new_t) is None


def test_end_to_end_type_narrowing_findings() -> None:
    old = (
        "from collections.abc import Sequence\n"
        "from typing import Optional\n\n"
        "def process(items: Sequence[int], label: Optional[str] = None) -> list[int]:\n"
        "    return list(items)\n"
    )
    new = (
        "from collections.abc import Sequence\n\n"
        "def process(items: list[int], label: str = '') -> Sequence[int] | None:\n"
        "    return items\n"
    )
    report = verify_source(old, new, path="typed.py")
    rules = [f.rule_id for f in report.findings]
    assert rules.count("APV030") == 2  # items narrowed and label narrowed
    assert rules.count("APV031") == 1  # return widened
