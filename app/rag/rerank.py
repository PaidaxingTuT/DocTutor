import json
from typing import Any

from openai import OpenAI

from app.config import settings
from app.core.errors import AppError

RERANK_CONTENT_LEN = 500

SYSTEM_PROMPT = """你是技术文档检索结果的重排器。根据用户问题判断候选块的相关性，从高到低重新排序。

规则：
1. 只能使用候选列表中已有的 id，不要编造 id。
2. 每个候选最多出现一次，尽量覆盖全部候选。
3. 优先选择直接、完整回答问题的块；只包含关键词但没有解释的块应排在后面。
4. 只返回 JSON，不要返回解释或 Markdown。格式为：
   {"ranking": [{"id": 1, "score": 9}, {"id": 2, "score": 4}]}
   score 是 0 到 10 的数字，ranking 按相关性从高到低排列。"""

FEW_SHOT_MESSAGES = [
    {
        "role": "user",
        "content": (
            "问题：ef_search 参数怎么设置？\n"
            "候选：\n"
            '[{"id": 1, "heading_path": "索引", "content": "HNSW 是一种向量索引。"},'
            ' {"id": 2, "heading_path": "索引 > 查询参数", '
            '"content": "SET hnsw.ef_search = 80; 该参数控制查询时的候选队列长度。"}]'
        ),
    },
    {
        "role": "assistant",
        "content": '{"ranking": [{"id": 2, "score": 9}, {"id": 1, "score": 2}]}',
    },
    {
        "role": "user",
        "content": (
            "问题：怎样提高嵌入检索速度？\n"
            "候选：\n"
            '[{"id": 3, "heading_path": "索引", "content": "HNSW 可以加速近似最近邻查询。"},'
            ' {"id": 4, "heading_path": "数据库", "content": "PostgreSQL 可以用 Docker 安装。"}]'
        ),
    },
    {
        "role": "assistant",
        "content": '{"ranking": [{"id": 3, "score": 8}, {"id": 4, "score": 1}]}',
    },
]


def get_llm_client() -> OpenAI:
    """使用现有聊天模型配置创建客户端，不引入额外的重排服务。"""
    return OpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
    )


def _parse_ranking(content: str) -> list[dict[str, Any]]:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].removesuffix("```").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AppError("LLM 重排返回格式无效", code="rerank_invalid_response", status_code=502) from exc

    ranking = data.get("ranking") if isinstance(data, dict) else None
    if not isinstance(ranking, list):
        raise AppError("LLM 重排缺少 ranking 列表", code="rerank_invalid_response", status_code=502)
    return [item for item in ranking if isinstance(item, dict)]


def llm_rerank(
    query: str,
    hits: list[dict[str, Any]],
    content_len: int = RERANK_CONTENT_LEN,
) -> list[dict[str, Any]]:
    """使用 few-shot 聊天模型对 RRF 候选重排，未返回的候选按原顺序补在后面。"""
    if not hits:
        return []

    candidates = [
        {
            "id": hit["id"],
            "heading_path": hit["heading_path"],
            "content": hit["content"][:content_len],
        }
        for hit in hits
    ]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *FEW_SHOT_MESSAGES,
        {
            "role": "user",
            "content": (
                f"问题：{query}\n"
                f"候选：\n{json.dumps(candidates, ensure_ascii=False)}"
            ),
        },
    ]

    try:
        response = get_llm_client().chat.completions.create(
            model=settings.llm_model,
            messages=messages,
            temperature=0,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or ""
    except Exception as exc:
        raise AppError("LLM 重排失败", code="rerank_failed", status_code=502) from exc

    ranking = _parse_ranking(content)
    by_id = {hit["id"]: hit for hit in hits}
    ordered: list[dict[str, Any]] = []
    seen: set[int] = set()

    for item in ranking:
        chunk_id = item.get("id")
        if chunk_id not in by_id or chunk_id in seen:
            continue
        try:
            score = float(item["score"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AppError("LLM 重排返回了无效分数", code="rerank_invalid_response", status_code=502) from exc
        result = dict(by_id[chunk_id])
        result["rerank_score"] = score
        result["rerank_rank"] = len(ordered) + 1
        ordered.append(result)
        seen.add(chunk_id)

    if not ordered:
        raise AppError("LLM 重排没有返回有效候选", code="rerank_invalid_response", status_code=502)

    for hit in hits:
        if hit["id"] not in seen:
            result = dict(hit)
            result["rerank_score"] = 0.0
            result["rerank_rank"] = len(ordered) + 1
            ordered.append(result)

    return ordered
