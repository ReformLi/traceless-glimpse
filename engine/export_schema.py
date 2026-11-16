"""导出 Pydantic 协议模型 schema → engine/schema/*.json（阶段 4 与 Kotlin 侧比对）。

输出与 Kotlin 侧 SchemaExporter 同构，只含 type / required / properties / x-nullable：
- enum 定义内联为 {"type":"string","enum":[...]}（Pydantic 的 $defs/$ref 解引用）；
- 嵌套模型降级为 {"type":"object"} 占位（阶段 4 对嵌套层做降级比对）；
- Optional 的 anyOf 取非 null 分支，并**保留可空性**为 `"x-nullable": true`（收尾⑤）——
  丢掉 null 分支后 `Optional[str]` 与 `str` 导出结果相同，双端「这条能不能是 null」就无从对账；
- 不可空字段不带该键（缺省即 false），两侧同规则才不会因「一侧写 false」判出差异；
- 运行期类型被刻意放宽的字段（`Any`）推不出形状，允许用 `Field(json_schema_extra=...)`
  手写协议形状与 `x-nullable`，导出器原样采信。

文件名与 shared/schema/ 一一对应（小写蛇形，见两侧 README）。勿手改。
"""
from __future__ import annotations

import json
from pathlib import Path

from models import (
    DownloadRequest,
    ErrorEnvelope,
    ErrorPayload,
    FormatInfo,
    FormatsResponse,
    FormatSelector,
    HealthResponse,
    PostAction,
    SelfcheckResponse,
    SniffResult,
    SniffResultsResponse,
    Task,
    TaskCreateRequest,
    TaskListResponse,
)

SCHEMA_DIR = Path(__file__).parent / "schema"

# 与 Kotlin 侧 SchemaExporter.X_NULLABLE 同名同义：这条字段允许出现 JSON null
X_NULLABLE = "x-nullable"

# 协议模型全集（14 个）：6 个核心实体 + 2 个请求体 + 2 个只读端点响应 + 4 个信封。
# P2-12 前这里只有前 6 个，请求体与响应全是 main.py 手搓 dict，合同只有客户端一边签字。
# 文件名与 shared/schema/ 一一对应，两侧列表必须同步改。
MODELS = [
    ("task", Task),
    ("sniff_result", SniffResult),
    ("format_info", FormatInfo),
    ("format_selector", FormatSelector),
    ("post_action", PostAction),
    ("error_payload", ErrorPayload),
    ("task_create_request", TaskCreateRequest),
    ("download_request", DownloadRequest),
    ("health_response", HealthResponse),
    ("selfcheck_response", SelfcheckResponse),
    ("sniff_results_response", SniffResultsResponse),
    ("formats_response", FormatsResponse),
    ("task_list_response", TaskListResponse),
    ("error_envelope", ErrorEnvelope),
]


def _resolve_ref(ref: str, defs: dict) -> dict:
    """$ref 解引用：enum 定义 → string+enum；其余（嵌套模型）→ object 占位。"""
    name = ref.split("/")[-1]
    definition = defs.get(name, {})
    if "enum" in definition:
        return {"type": "string", "enum": list(definition["enum"])}
    return {"type": "object"}


def _base_prop(prop: dict, defs: dict) -> dict:
    """丢掉可空包装后的基础类型（与 Kotlin 侧 typeOf 的分支一一对应）。

    顶层 ``type`` 优先于 ``anyOf``：Pydantic 自己不会给同一字段同时发这两个键
    （联合类型只发 anyOf），两者并存只可能是 ``json_schema_extra`` 手写了协议形状
    ——那是字段作者在明确声明「别去推断，就按这个类型对账」，推断结果必须让路。
    """
    if "$ref" in prop:
        return _resolve_ref(prop["$ref"], defs)
    if "type" in prop:
        if prop["type"] == "string" and "enum" in prop:
            return {"type": "string", "enum": list(prop["enum"])}
        return {"type": prop["type"]}
    if "anyOf" in prop:
        non_null = [b for b in prop["anyOf"] if not _is_null_branch(b)]
        if len(non_null) == 1:
            return _base_prop(non_null[0], defs)
        return {"type": "object"}
    return {"type": "object"}


def _is_null_branch(branch: dict) -> bool:
    """Pydantic v2 的 null 分支固定写成 {"type": "null"}。"""
    return branch.get("type") == "null"


def _is_nullable(prop: dict) -> bool:
    """这条字段在 JSON 里是否允许出现 null。"""
    if "anyOf" in prop:
        return any(_is_null_branch(b) for b in prop["anyOf"])
    return prop.get("type") == "null"


def _simplify_prop(prop: dict, defs: dict) -> dict:
    out = _base_prop(prop, defs)
    # 第二条可空性来源：字段用 Field(json_schema_extra={"x-nullable": True}) 显式声明。
    # 只有运行期类型被刻意放宽（如 DownloadRequest.hlsConcurrency 用 Any 承接坏值）
    # 时才需要——那种字段 Pydantic 推不出任何形状，协议上的可空性只能手写。
    if _is_nullable(prop) or prop.get(X_NULLABLE):
        out[X_NULLABLE] = True
    return out


def simplify(model) -> dict:
    """model_json_schema() → 仅 type/required/properties/x-nullable 的简写 schema。"""
    schema = model.model_json_schema()
    defs = schema.get("$defs", {})
    properties = {
        name: _simplify_prop(prop, defs)
        for name, prop in schema.get("properties", {}).items()
    }
    return {"type": "object", "required": schema.get("required", []), "properties": properties}


def export_all() -> list[Path]:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    for name, model in MODELS:
        path = SCHEMA_DIR / f"{name}.json"
        path.write_text(
            json.dumps(simplify(model), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        written.append(path)
    return written


if __name__ == "__main__":
    for path in export_all():
        print(f"wrote {path}")
