from __future__ import annotations

from ast_patch_verify import Severity, verify_source


def _rule_ids(old: str, new: str, **kwargs) -> list[str]:
    report = verify_source(old, new, path="pkg/mod.py", **kwargs)
    return [f.rule_id for f in report.findings]


def test_clean_backward_compatible_patch_reports_zero_findings() -> None:
    old = """
    from collections.abc import Sequence

    def fetch(url: str, timeout: float = 5.0) -> dict[str, str]:
        return {"url": url}

    class Client:
        def __init__(self, host: str) -> None:
            self.host = host

        @property
        def endpoint(self) -> str:
            return self.host
    """
    new = """
    from collections.abc import Sequence

    def fetch(url: str | bytes, timeout: float = 10.0, *, retries: int = 2) -> dict[str, str]:
        \"\"\"Widened param type and added optional kwonly param.\"\"\"
        return {"url": str(url)}

    class Client:
        def __init__(self, host: str, port: int = 443) -> None:
            self.host = host
            self.port = port

        @property
        def endpoint(self) -> str:
            return f"{self.host}:{self.port}"

        def ping(self) -> bool:
            return True
    """
    report = verify_source(_dedent(old), _dedent(new), path="client.py")
    assert report.findings == []
    assert report.error_count == 0
    assert report.warning_count == 0


def test_removed_public_function_and_class_and_method() -> None:
    old = _dedent(
        """
        def compute(x: int) -> int:
            return x + 1

        def _internal() -> None:
            pass

        class Service:
            def run(self) -> None:
                pass

            def stop(self) -> None:
                pass

        class LegacyAdapter:
            def connect(self) -> None:
                pass
        """
    )
    new = _dedent(
        """
        class Service:
            def run(self) -> None:
                pass
        """
    )
    report = verify_source(old, new, path="service.py")
    by_sym = {(f.symbol, f.rule_id) for f in report.findings}
    assert ("compute", "APV001") in by_sym
    assert ("LegacyAdapter", "APV001") in by_sym
    assert ("Service.stop", "APV001") in by_sym
    # Private function removal is ignored by default
    assert ("_internal", "APV001") not in by_sym


def test_include_private_flags_private_symbol_removals() -> None:
    old = "def _secret_helper(x):\n    return x\n"
    new = ""
    assert _rule_ids(old, new) == []
    assert _rule_ids(old, new, include_private=True) == ["APV001"]


def test_dunder_all_controls_public_surface() -> None:
    old = _dedent(
        """
        __all__ = ["exported"]

        def exported() -> int:
            return 1

        def unexported() -> int:
            return 2
        """
    )
    new = _dedent(
        """
        __all__ = ["exported"]

        def exported() -> int:
            return 1
        """
    )
    assert _rule_ids(old, new) == []


def test_renamed_public_function_and_method_detection() -> None:
    old = _dedent(
        """
        def parse_record(raw: str, strict: bool = True) -> dict[str, str]:
            items = raw.strip().split(",")
            if strict and not items:
                raise ValueError("empty")
            return {"first": items[0]}

        class Store:
            def load_entry(self, key: str, default: str | None = None) -> str | None:
                data = self._cache.get(key)
                return data if data is not None else default
        """
    )
    new = _dedent(
        """
        def decode_record(raw: str, strict: bool = True) -> dict[str, str]:
            items = raw.strip().split(",")
            if strict and not items:
                raise ValueError("empty")
            return {"first": items[0]}

        class Store:
            def fetch_entry(self, key: str, default: str | None = None) -> str | None:
                data = self._cache.get(key)
                return data if data is not None else default
        """
    )
    report = verify_source(old, new, path="store.py")
    renames = [f for f in report.findings if f.rule_id == "APV002"]
    assert len(renames) == 2
    details = {(f.old_detail, f.new_detail) for f in renames}
    assert ("parse_record", "decode_record") in details
    assert ("Store.load_entry", "Store.fetch_entry") in details


def test_parameter_removed_reordered_and_shifted() -> None:
    old = _dedent(
        """
        def connect(host: str, port: int, timeout: float = 3.0) -> None:
            pass

        def paginate(limit: int, offset: int = 0) -> None:
            pass

        def variadic(*args, **kwargs) -> None:
            pass
        """
    )
    new = _dedent(
        """
        def connect(port: int, host: str) -> None:
            pass

        def paginate(limit: int, cursor: str = "", offset: int = 0) -> None:
            pass

        def variadic() -> None:
            pass
        """
    )
    report = verify_source(old, new, path="api.py")
    pairs = {(f.symbol, f.rule_id) for f in report.findings}
    assert ("connect", "APV003") in pairs  # timeout removed
    assert ("connect", "APV004") in pairs  # host/port reordered
    assert ("paginate", "APV004") in pairs  # cursor inserted before offset
    # Both *args and **kwargs removed
    var_removals = [f for f in report.findings if f.symbol == "variadic" and f.rule_id == "APV003"]
    assert len(var_removals) == 2


def test_required_param_added_default_removed_and_kind_narrowed() -> None:
    old = _dedent(
        """
        def build(name: str, verbose: bool = False, mode: str = "fast") -> None:
            pass
        """
    )
    new = _dedent(
        """
        def build(name: str, /, verbose: bool, *, mode: str = "fast", target: str) -> None:
            pass
        """
    )
    report = verify_source(old, new, path="build.py")
    rules = [f.rule_id for f in report.findings]
    assert "APV005" in rules  # name -> posonly, mode -> kwonly
    assert "APV006" in rules  # target added without default
    assert "APV007" in rules  # verbose default removed


def test_async_contract_change_detected() -> None:
    old = "def fetch(url: str) -> str:\n    return url\n"
    new = "async def fetch(url: str) -> str:\n    return url\n"
    report = verify_source(old, new)
    assert [f.rule_id for f in report.findings] == ["APV008"]
    assert report.findings[0].severity == Severity.ERROR


def test_dropped_semantic_and_custom_decorators() -> None:
    old = _dedent(
        """
        @login_required
        @cache_result(ttl=60)
        def dashboard(user_id: int) -> str:
            return str(user_id)

        class Model:
            @property
            def label(self) -> str:
                return "x"

            @staticmethod
            def version() -> int:
                return 1

            @classmethod
            def from_env(cls) -> "Model":
                return cls()
        """
    )
    new = _dedent(
        """
        @cache_result(ttl=30)
        def dashboard(user_id: int) -> str:
            return str(user_id)

        class Model:
            def label(self) -> str:
                return "x"

            def version() -> int:
                return 1

            def from_env(cls) -> "Model":
                return cls()
        """
    )
    report = verify_source(old, new, path="views.py")
    by_sym = {(f.symbol, f.rule_id, f.severity) for f in report.findings}
    assert ("dashboard", "APV011", Severity.WARNING) in by_sym
    assert ("Model.label", "APV010", Severity.ERROR) in by_sym
    assert ("Model.version", "APV010", Severity.ERROR) in by_sym
    assert ("Model.from_env", "APV010", Severity.ERROR) in by_sym
    # cache_result changed arguments only, not dropped
    assert not any("cache_result" in f.message for f in report.findings)


def test_mutable_default_regression_vs_preexisting() -> None:
    old = _dedent(
        """
        def existing_debt(items: list[str] = []) -> list[str]:
            return items

        def clean_fn(tags: list[str] | None = None) -> list[str]:
            return tags or []
        """
    )
    new = _dedent(
        """
        def existing_debt(items: list[str] = []) -> list[str]:
            return items

        def clean_fn(tags: list[str] | None = []) -> list[str]:
            return tags or []

        def brand_new(cfg: dict[str, int] = {}, seen: set[str] = set()) -> None:
            pass
        """
    )
    report = verify_source(old, new, path="defaults.py")
    mut_findings = [f for f in report.findings if f.rule_id == "APV020"]
    symbols_and_details = [(f.symbol, f.new_detail) for f in mut_findings]
    assert ("clean_fn", "[]") in symbols_and_details
    assert ("brand_new", "{}") in symbols_and_details
    assert ("brand_new", "set()") in symbols_and_details
    # Pre-existing mutable default is not reported as a regression
    assert all(f.symbol != "existing_debt" for f in mut_findings)


def test_bare_except_added_detected_without_flagging_preexisting() -> None:
    old = _dedent(
        """
        def legacy() -> None:
            try:
                risky()
            except:
                pass

        def modern() -> None:
            try:
                risky()
            except ValueError:
                pass
        """
    )
    new = _dedent(
        """
        def legacy() -> None:
            try:
                risky()
            except:
                pass

        def modern() -> None:
            try:
                risky()
            except:
                pass

        def newly_added() -> None:
            try:
                risky()
            except:
                pass
        """
    )
    report = verify_source(old, new, path="handlers.py")
    bares = [f for f in report.findings if f.rule_id == "APV040"]
    assert {f.symbol for f in bares} == {"modern", "newly_added"}


def test_syntax_error_produces_structured_finding() -> None:
    old = "def ok(x: int) -> int:\n    return x\n"
    new = "def ok(x: int -> int:\n    return x\n"
    report = verify_source(old, new, path="broken.py")
    assert len(report.findings) == 1
    assert report.findings[0].rule_id == "APV099"
    assert report.findings[0].severity == Severity.ERROR


def test_ignore_rules_by_id_and_slug() -> None:
    old = "def f(x=None):\n    pass\n"
    new = "def f(x=[]):\n    try:\n        pass\n    except:\n        pass\n"
    full = verify_source(old, new)
    assert {f.rule_id for f in full.findings} == {"APV020", "APV040"}

    filtered = verify_source(old, new, ignore_rules={"APV020", "bare-except-added"})
    assert filtered.findings == []


def _dedent(text: str) -> str:
    import textwrap

    return textwrap.dedent(text).lstrip("\n")
