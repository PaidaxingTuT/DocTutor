from openai import OpenAI

from app.config import settings


def get_embed_client() -> OpenAI:
    """按配置构造 Embedding 客户端（延迟初始化，避免 import 时产生副作用）"""
    return OpenAI(
        api_key=settings.embed_api_key,
        base_url=settings.embed_base_url,
    )


def embed_texts(texts: list[str], batch_size: int = 32) -> list[list[float]]:
    """分批调用 Embedding 接口，返回与 texts 严格一一对应的向量列表"""
    if not texts:
        return []

    client = get_embed_client()
    all_vectors: list[list[float]] = []

    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        resp = client.embeddings.create(
            model=settings.embed_model,
            input=batch,
        )
        # API 不保证返回项顺序与输入一致，按 item.index 还原顺序
        batch_vectors: list[list[float]] = [[] for _ in range(len(batch))]
        for item in resp.data:
            batch_vectors[item.index] = item.embedding
        all_vectors.extend(batch_vectors)

    return all_vectors
