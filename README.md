# DocTutor

DocTutor 是一个面向技术文档的入库与检索服务，基于 FastAPI、PostgreSQL 和 pgvector。

当前已经实现：

- 多格式文档解析：Markdown、TXT、DOCX、XLSX、HTML、文本型 PDF
- 按 Markdown 结构切块，支持标题层级、代码块、表格和列表
- 文档切块向量化，并写入 pgvector
- 向量检索
- PostgreSQL 全文关键词检索
- 向量检索与关键词检索的 RRF 混合融合
- 可选的 Cross-Encoder 重排（`BAAI/bge-reranker-v2-m3`）
- 按 `doc_id`、`has_code` 过滤检索结果

当前检索接口返回匹配的原文块，不生成自然语言回答。

## 功能概览

| 能力 | 说明 |
| --- | --- |
| 文档上传 | 支持 JSON 提交 Markdown 正文，或上传本地文件 |
| 格式解析 | 根据文件后缀选择解析器，统一转成文本或 Markdown |
| 结构切块 | 保留标题路径、代码块、表格等结构，控制块长度并支持块间重叠 |
| 向量化 | 调用 OpenAI 兼容的 Embedding 接口，为每个切块生成向量 |
| 向量存储 | 使用 pgvector 的 `vector` 列和 HNSW 余弦距离索引 |
| 向量检索 | 计算问题向量与文档块的余弦距离，返回最相近的块 |
| 关键词检索 | 使用 PostgreSQL `tsvector` 全文索引和 GIN 索引，返回相关度最高的块 |
| 混合检索 | 同时执行向量检索和关键词检索，按 RRF 排名融合两路结果 |
| 重排 | 可选调用独立的重排模型，对 RRF 候选重新打分排序 |
| 元数据过滤 | 支持按文档 `doc_id` 和是否含代码围栏 `has_code` 过滤 |

## 快速开始

### 环境要求

- Python 3.12 或更高版本
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL，并安装 pgvector 扩展

### 安装依赖和运行测试

在仓库根目录执行。示例命令使用 Bash 或 Git Bash。

```bash
uv sync --locked
uv run --locked --env-file .env.example python -m pytest -q
```

测试使用内存生成的 Office/PDF 样例和测试替身，不需要连接真实数据库或调用真实模型即可运行。

### 配置环境变量

复制配置模板：

```bash
cp .env.example .env
```

`.env` 已被 `.gitignore` 忽略，不会提交到仓库。

| 配置项 | 说明 |
| --- | --- |
| `APP_NAME` | 应用名称，健康检查会返回 |
| `APP_ENV` | 环境标识，例如 `dev` |
| `DATABASE_URL` | PostgreSQL 连接串，需要指向已安装 pgvector 的数据库 |
| `EMBED_API_KEY` | Embedding 服务 API Key |
| `EMBED_BASE_URL` | OpenAI 兼容的 Embedding 服务地址 |
| `EMBED_MODEL` | Embedding 模型，默认 `BAAI/bge-m3` |
| `EMBED_DIM` | 向量维度，默认 `1024`，需要与模型输出及数据库列一致 |
| `RERANKER_API_KEY` | 重排服务 API Key |
| `RERANKER_BASE_URL` | 重排服务地址，默认指向 SiliconFlow 的 `/v1` |
| `RERANKER_MODEL` | 重排模型，默认 `BAAI/bge-reranker-v2-m3` |
| `LLM_API_KEY` | 聊天模型 API Key，当前检索流程不使用 |
| `LLM_BASE_URL` | OpenAI 兼容聊天模型服务地址，当前检索流程不使用 |
| `LLM_MODEL` | 聊天模型名称，当前检索流程不使用 |

入库时，切块正文会发送给配置的 Embedding 服务；向量检索时，查询文本会发送给 Embedding 服务。关键词检索只访问 PostgreSQL，不调用 Embedding。开启重排时，查询文本和重排候选块会发送给配置的 `RERANKER_*` 服务，并消耗对应服务额度。

### 启动服务

```bash
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

启动后可以访问：

- Swagger UI：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

```bash
curl -sS http://127.0.0.1:8000/health
```

配置正常时返回类似：

```json
{"status":"ok","app":"DocTutor","env":"dev"}
```

> 第一次入库时，服务会调用 `init_db()` 尝试启用 `vector` 扩展、创建 `doc_chunk` 表及索引。数据库账号需要具备相应权限。检索接口本身不会建表或补列，因此新库或旧表需要先执行一次入库。

## 接口说明

### `GET /health`

返回应用状态、应用名称和环境标识。

### `POST /rag/ingest`

直接提交 Markdown 正文入库。相同的 `doc_id` 会替换原有切块，不同 `doc_id` 可以并存。

请求体为 JSON：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `doc_id` | string | 是 | - | 文档唯一标识，不能为空 |
| `content` | string | 是 | - | Markdown 正文，不能为空 |
| `max_len` | int | 否 | `800` | 单块目标长度，范围 100～4000 |
| `overlap` | int | 否 | `100` | 相邻块重叠字符数，范围 0～500 |

示例：

```bash
curl -sS http://127.0.0.1:8000/rag/ingest --json @- <<'JSON'
{
  "doc_id": "demo-hnsw",
  "content": "# 索引\n\nHNSW 是一种向量索引。\n\n## 查询参数\n\n```sql\nSET hnsw.ef_search = 80;\n```",
  "overlap": 0
}
JSON
```

响应：

```json
{"doc_id":"demo-hnsw","chunks_inserted":2}
```

### `POST /rag/ingest/file`

上传本地文件并入库，使用 `multipart/form-data`。

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `file` | 文件 | 是 | - |
| `doc_id` | string | 是 | - |
| `max_len` | int | 否 | `800` |
| `overlap` | int | 否 | `100` |

支持的扩展名（忽略大小写）：

| 格式 | 解析方式 |
| --- | --- |
| `.md`、`.markdown` | 保留 Markdown 文本 |
| `.txt` | UTF-8 文本解码 |
| `.docx` | MarkItDown 转 Markdown |
| `.xlsx` | MarkItDown 转 Markdown，工作表名作为二级标题 |
| `.html`、`.htm` | MarkItDown 转 Markdown |
| `.pdf` | pypdf 提取文本，仅支持可提取文字的 PDF |

示例：

```bash
curl -sS http://127.0.0.1:8000/rag/ingest/file \
  --form-string 'doc_id=demo-sheet' \
  --form-string 'overlap=0' \
  -F 'file=@index.xlsx'
```

响应除 `doc_id`、`chunks_inserted` 外，还包含：

```json
{
  "doc_id": "demo-sheet",
  "chunks_inserted": 2,
  "filename": "index.xlsx",
  "source_type": "xlsx",
  "parser_name": "markitdown",
  "metadata": {}
}
```

PDF 的 `metadata` 会包含 `page_count`。

### `POST /rag/search`

向量检索。请求体为 JSON：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `doc_id` | string | 是 | - | 限定检索的文档 |
| `query` | string | 是 | - | 查询问题 |
| `top_k` | int | 否 | `5` | 返回数量，范围 1～20 |
| `has_code` | bool/null | 否 | `null` | `true` 只查含代码围栏的块，`false` 只查不含代码围栏的块，省略或 `null` 不限制 |

示例：

```bash
curl -sS http://127.0.0.1:8000/rag/search --json @- <<'JSON'
{
  "doc_id": "demo-hnsw",
  "query": "怎样调整 HNSW 查询参数？",
  "top_k": 3,
  "has_code": true
}
JSON
```

返回命中块：

```json
{
  "doc_id": "demo-hnsw",
  "query": "怎样调整 HNSW 查询参数？",
  "hits": [
    {
      "id": 3,
      "heading_path": "索引 > 查询参数",
      "section_index": 1,
      "chunk_index": 0,
      "has_code": true,
      "content": "## 查询参数\n\n```sql\nSET hnsw.ef_search = 80;\n```",
      "distance": 0.42
    }
  ]
}
```

- `distance` 是余弦距离，越小越相近，具体数值取决于 Embedding 模型。
- 没有命中时返回 `hits: []`。
- `id` 是数据库中的块主键。

### `POST /rag/search/keyword`

关键词检索。请求参数与向量检索相同，但命中结果返回 `score` 而不是 `distance`。

```bash
curl -sS http://127.0.0.1:8000/rag/search/keyword --json @- <<'JSON'
{
  "doc_id": "demo-hnsw",
  "query": "ef_search",
  "top_k": 3,
  "has_code": true
}
JSON
```

响应：

```json
{
  "doc_id": "demo-hnsw",
  "query": "ef_search",
  "hits": [
    {
      "id": 3,
      "heading_path": "索引 > 查询参数",
      "section_index": 1,
      "chunk_index": 0,
      "has_code": true,
      "content": "## 查询参数\n\n```sql\nSET hnsw.ef_search = 80;\n```",
      "score": 0.0991
    }
  ]
}
```

- 关键词检索不调用 Embedding。
- `score` 越大越相关。
- 当前使用 PostgreSQL `simple` 分词配置。
- 生成全文索引和查询时都会把 `.`、`_`、`/`、`-` 转成空格，便于匹配 `ef_search`、`doc_chunk` 等技术标识符。
- 中文按连续词组匹配，完整中文句子通常可以匹配，局部词搜索可能无法命中。

### `POST /rag/search/hybrid`

混合检索。在同一个数据库连接中分别执行向量检索和关键词检索，再用 RRF（Reciprocal Rank Fusion）按排名融合两路结果。

请求参数在向量检索参数的基础上增加：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `doc_id` | string | 是 | - | 限定检索的文档 |
| `query` | string | 是 | - | 查询问题 |
| `top_k` | int | 否 | `5` | 融合后返回数量，范围 1～20 |
| `has_code` | bool/null | 否 | `null` | 同向量/关键词检索 |
| `candidate_k` | int | 否 | `20` | 每一路各自召回的候选数量，范围 1～100 |
| `rrf_k` | int | 否 | `60` | RRF 公式中的平滑参数，范围 1～1000 |
| `rerank` | bool | 否 | `false` | 是否启用重排模型重排 |
| `rerank_candidate_k` | int | 否 | `10` | 送入重排模型的候选数量，范围 1～50 |

RRF 公式：

\[
\text{rrf\_score}(d)=\sum_{r\in\{\text{vector},\text{keyword}\}}\frac{1}{rrf\_k+\text{rank}_r(d)}
\]

- 两路命中同一个块时，分数相加。
- 只命中一路的块仍然保留。
- 按 `rrf_score` 降序排序，同分按 `id` 升序。
- 未开启重排时，最终结果只保留前 `top_k` 条。
- 只有向量检索会调用 Embedding，关键词检索不会额外调用模型。
- 开启 `rerank` 时，RRF 先取 `rerank_candidate_k` 个候选，再交给重排模型重新打分并截取前 `top_k` 条。
- 重排调用独立的 Cross-Encoder 服务：`POST {RERANKER_BASE_URL}/rerank`，使用 `RERANKER_MODEL` 指定的模型。候选文档由 `heading_path` 和截断为 500 字符的 `content` 组成，一次请求批量打分。

示例：

```bash
curl -sS http://127.0.0.1:8000/rag/search/hybrid --json @- <<'JSON'
{
  "doc_id": "demo-hnsw",
  "query": "ef_search 怎么设置",
  "top_k": 5,
  "has_code": true,
  "candidate_k": 20,
  "rrf_k": 60,
  "rerank": true,
  "rerank_candidate_k": 10
}
JSON
```

响应：

```json
{
  "doc_id": "demo-hnsw",
  "query": "ef_search 怎么设置",
  "hits": [
    {
      "id": 3,
      "heading_path": "索引 > 查询参数",
      "section_index": 1,
      "chunk_index": 0,
      "has_code": true,
      "content": "## 查询参数\n\n```sql\nSET hnsw.ef_search = 80;\n```",
      "rrf_score": 0.0325,
      "vector_rank": 1,
      "keyword_rank": 1,
      "rerank_score": 0.92,
      "rerank_rank": 1
    }
  ]
}
```

- `rrf_score` 是融合后的排名分数，不与原来的 `distance` 或 `score` 直接比较。
- `vector_rank` 和 `keyword_rank` 表示该块在对应一路中的排名，未命中时为 `null`。
- 开启 `rerank` 时返回 `rerank_score` 和 `rerank_rank`，其中 `rerank_score` 来自重排服务返回的 `relevance_score`，分数越高越相关。
- 未开启 `rerank` 时，`rerank_score` 和 `rerank_rank` 为 `null`，且不会调用重排服务。
- 混合检索结果不返回原始 `distance` 或 `score`。

## 数据处理流程

### 文件入库

```text
上传文件
  ↓
POST /rag/ingest/file
  ↓
ParserFactory.create() 根据文件后缀选择解析器
  ↓
BaseParser.parse()
  ↓
具体解析器 -> ParsedDocument
  ↓
service.ingest_document()
  ↓
build_chunks() 生成带元数据的 chunk
  ↓
insert_chunks()
  ├── embed_texts() 生成向量
  └── 写入 doc_chunk
```

直接调用 `POST /rag/ingest` 时，Markdown 正文已经是解析后的文本，会跳过解析器，直接进入 `service.ingest_document()`。

### 文档切块

切块逻辑位于 `app/rag/chunk.py`：

1. `strip_frontmatter()` 去掉文首 `---` 包裹的 frontmatter。
2. `split_by_heading()` 按标题层级生成章节和 `heading_path` 面包屑路径。
3. `parse_units()` 将代码块、Markdown 表格和列表保留为整体单元。
4. 普通长段落由 `split_long_paragraph()` 优先按句号、问号、感叹号或换行切分。
5. 超过 `max_len` 的表格由 `split_table_rows()` 按数据行分组，续块重新带表头行和分隔行。
6. `add_overlap()` 从第二块开始尝试添加前一块末尾内容作为重叠，并在中间补空行。

没有标题的内容会归入 `(untitled)`。代码块、列表和单行超长的表格块可能超过 `max_len`，这是为了保证块内结构完整。

### 向量检索

```text
POST /rag/search
  ↓
search_document()
  ↓
register_vector(conn)
  ↓
search_vector()
  ↓
embed_texts([query]) 生成问题向量
  ↓
embedding <=> 查询向量，按 distance ASC 排序
  ↓
返回 SearchResponse
```

### 关键词检索

```text
POST /rag/search/keyword
  ↓
search_keyword_document()
  ↓
search_keyword()
  ↓
websearch_to_tsquery('simple', ...) + tsv @@ query
  ↓
ts_rank(tsv, query) 排序
  ↓
返回 KeywordSearchResponse
```

### 混合检索

```text
POST /rag/search/hybrid
  ↓
search_hybrid_document()
  ↓
同一个数据库连接
  ├── search_vector()    → 向量 Top candidate_k
  └── search_keyword()   → 关键词 Top candidate_k
  ↓
rrf_fuse() 按 id 去重、累加 1 / (rrf_k + rank)
  ↓
rerank 是否开启？
  ├── 否：按 rrf_score DESC, id ASC 截取 top_k
  └── 是：取 rerank_candidate_k 个候选 → rerank_hits() 调用重排模型 → 截取 top_k
  ↓
返回 HybridSearchResponse
```

## 数据库结构

当前使用一张 `doc_chunk` 表保存切块、元数据和索引字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigserial | 数据库主键 |
| `doc_id` | text | 文档唯一标识 |
| `source_type` | text | 来源格式，如 `markdown`、`pdf`、`xlsx` |
| `filename` | text | 上传文件名；直接提交 Markdown 时为空 |
| `heading_path` | text | 标题面包屑路径 |
| `section_index` | int | 章节目录序号 |
| `chunk_index` | int | 当前章节内的块序号 |
| `char_count` | int | 块字符数 |
| `has_code` | boolean | 是否包含代码围栏 |
| `content` | text | 最终块正文 |
| `embedding` | vector | 块向量，维度为 `EMBED_DIM` |
| `tsv` | tsvector | 由 `content` 自动生成的全文检索向量 |

已创建的索引：

- `idx_doc_chunk_doc_id`：按 `doc_id` 过滤
- `idx_doc_chunk_embedding_hnsw`：HNSW + `vector_cosine_ops`，用于余弦距离向量检索
- `idx_doc_chunk_tsv_gin`：GIN，用于关键词全文检索

`init_db()` 还会对旧表使用 `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` 补齐缺少的列。

## 测试

运行全部离线测试：

```bash
uv run --locked --env-file .env.example python -m pytest -q
```

当前测试覆盖：

- Markdown 结构切块、标题栈、代码块、表格拆行和重叠边界
- 多格式解析器选择和上传接口
- 向量化分批处理与向量顺序还原
- 向量索引字段、关键词索引字段写入
- 向量检索和关键词检索的过滤与排序 SQL
- RRF 融合的排名计算、去重、同分排序和截断
- 重排服务的请求参数、候选截断、结果解析和错误处理
- FastAPI 入库、向量/关键词/混合检索、可选重排和参数校验接口

## 项目结构

```text
DocTutor/
├── app/
│   ├── main.py                 # FastAPI 应用和路由注册
│   ├── config.py               # 环境变量配置
│   ├── core/
│   │   ├── errors.py           # 统一业务错误
│   │   └── log.py              # 日志配置
│   ├── routers/
│   │   ├── health.py           # 健康检查
│   │   └── rag.py              # 入库和检索接口
│   └── rag/
│       ├── parsers/
│       │   ├── base.py         # 解析器基类
│       │   ├── factory.py      # 解析器工厂
│       │   ├── markdown.py     # Markdown 解析
│       │   ├── text.py         # TXT 解析
│       │   ├── markitdown.py   # DOCX/XLSX/HTML 解析
│       │   ├── pdf.py          # PDF 解析
│       │   └── schemas.py      # ParsedDocument
│       ├── chunk.py            # 结构感知切块
│       ├── embed.py            # Embedding 调用
│       ├── fusion.py           # RRF 混合检索融合
│       ├── rerank.py           # 重排模型调用
│       ├── service.py          # 公共入库流程
│       └── store.py            # PostgreSQL/pgvector 存储与检索
├── scripts/
│   ├── embedding.py            # Embedding 调用示例
│   └── ingest_demo.py          # 本地入库/检索演示脚本
├── tests/
│   ├── test_chunk.py
│   ├── test_parser_factory.py
│   ├── test_ingest_file.py
│   ├── test_store.py
│   ├── test_fusion.py
│   ├── test_rerank.py
│   ├── test_rag_api.py
│   ├── test_health.py
│   └── test_errors.py
├── .env.example
├── pyproject.toml
└── uv.lock
```

## 当前限制

- 只返回检索到的原文块，不生成总结或教学回答。
- PDF 仅支持可提取文字的文本型 PDF；加密 PDF 或没有可提取文字的 PDF 会返回错误。
- 不支持旧版 `.doc`、`.xls`。
- 关键词检索使用 PostgreSQL `simple` 配置，中文局部词匹配能力有限。
- 代码围栏、列表和单行超长表格可能使最终块超过 `max_len`。
- `overlap` 当前可能跨章节或跨工作表带入上一块内容；需要每张工作表独立时，上传参数传 `overlap=0`。
- 上传接口会一次读取整个文件到内存，当前没有文件大小限制。
- 更换 Embedding 模型或修改 `EMBED_DIM` 后，已有向量需要重新生成，并确保数据库列维度匹配。
- 检索不会自动初始化数据库；新库或旧表需要先执行一次入库触发 `init_db()`。
- 开启重排会增加一次外部重排请求和响应延迟，候选正文会截断为 500 字符后发送给配置的 `RERANKER_*` 服务，排序质量取决于所选重排模型。
- 重排服务未返回的候选会按 RRF 原顺序补在末尾，`rerank_score` 记为 `0.0`。
