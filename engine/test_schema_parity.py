"""P2-12：契约模型清单三处同步的钉子。

模型全集原本写在三个手维护的地方——`export_schema.MODELS`、
`scripts/check_schema.py` 的 `MODELS`、`:shared:exportSchemas` 的 `EXPORTED_MODELS`。
只改其中一处不会让任何东西失败：check_schema 只比自己列表里的名字，漏掉的模型
两边都不检查，等于悄悄退出合同。这三条用例让「必须同步」从注释变成红绿灯。
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import export_schema

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_SCHEMA = REPO_ROOT / "scripts" / "check_schema.py"
KOTLIN_EXPORTER = (
    REPO_ROOT
    / "shared"
    / "src"
    / "jvmMain"
    / "kotlin"
    / "com"
    / "hpu"
    / "browseguard"
    / "shared"
    / "schema"
    / "ExportSchemas.kt"
)


def _engine_names() -> list[str]:
    return [name for name, _ in export_schema.MODELS]


def _check_schema_names() -> list[str]:
    tree = ast.parse(CHECK_SCHEMA.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "MODELS" for target in node.targets
        ):
            return [element.value for element in node.value.elts]
    raise AssertionError("scripts/check_schema.py 里找不到模块级 MODELS 列表")


def _kotlin_names() -> list[str]:
    # 条目形如 `"task" to Task.serializer(),`
    return re.findall(r'^\s*"([a-z_]+)"\s+to\s+\w+\.serializer\(\)', KOTLIN_EXPORTER.read_text(encoding="utf-8"), re.M)


def test_all_three_lists_declare_the_same_models() -> None:
    engine_names = _engine_names()
    assert _check_schema_names() == engine_names
    assert _kotlin_names() == engine_names


def test_every_declared_model_is_a_protocol_model_not_a_placeholder() -> None:
    # 空列表会让上面那条「三处相等」变成 0 == 0 的假绿。
    names = _engine_names()
    assert len(names) >= 14
    assert len(set(names)) == len(names)


def test_both_sides_have_a_schema_file_for_every_declared_model() -> None:
    missing = [
        f"{side}/{name}.json"
        for name in _engine_names()
        for side, directory in (
            ("engine/schema", REPO_ROOT / "engine" / "schema"),
            ("shared/schema", REPO_ROOT / "shared" / "schema"),
        )
        if not (directory / f"{name}.json").exists()
    ]
    assert missing == [], f"缺少 schema 产物（先跑两个导出器）: {missing}"