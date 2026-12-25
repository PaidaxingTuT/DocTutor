# DocTutor

DocTutor 面向技术文档学习。当前可以上传讲义或直接提交 Markdown，再用自然语言或精确词项从指定文档里找出相关段落和代码。向量检索返回余弦距离，关键词检索返回全文相关度。

**当前进度为 V1 的文档入库、向量检索与关键词检索。** RRF 融合、重排、顺序讲解和出题判分仍在规划中。

- 想先看到结果，可以从下面的离线测试或接口示例开始。
- 想跟着代码读一遍，见 [从 TXT 和 Excel 上传到向量与关键词检索](docs/rag.md)。文中用同一份 Excel 对比了两种 `overlap` 设置。

## 先跑离线测试

使用 Python 3.12 或更高版本和 [uv](https://docs.astral.sh/uv/)。以下命令在仓库根目录执行，Shell 示例使用 Bash 或 Git Bash。

```bash
uv sync --locked
uv run --locked --env-file .env.example python -m pytest -q
```

首次安装依赖需要访问包源。测试使用内存生成的 Office 和 PDF 样例，数据库与模型调用由测试替身代替。只跑测试无需配置真实密钥或启动数据库。

## 启动本地服务

### 1. 准备配置

准备一个已安装 pgvector 的 PostgreSQL 实例，并提前创建目标数据库。首次入库时，程序会尝试启用 `vector` 扩展、创建或补齐 `doc_chunk` 表并创建索引。数据库账号需要相应权限。

如果还没有 `.env`，从 [配置模板](.env.example) 复制一份。已有配置可直接沿用。

```bash
if [ ! -e .env ]; then cp .env.example .env; fi
```

| 配置项 | 如何填写 |
| --- | --- |
| `APP_NAME`、`APP_ENV` | 本地开发可保留模板值，`/health` 会返回它们。 |
| `DATABASE_URL` | 指向目标库的 PostgreSQL 连接串，核对用户名、密码、主机、端口和库名。 |
| `EMBED_BASE_URL`、`EMBED_API_KEY` | 提供 OpenAI 兼容 Embeddings 接口的服务地址和凭证。 |
| `EMBED_MODEL`、`EMBED_DIM` | 默认 `BAAI/bge-m3` 和 `1024`。维度要与模型输出和库中 `embedding` 列一致。 |
| `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` | 配置加载时要求这些键存在。当前接口只使用 Embedding，保留模板中的聊天模型配置即可。 |

**数据去向**　入库会把切块正文发送给配置的 Embedding 服务，向量检索会发送查询文本；关键词检索只查询 PostgreSQL，不调用 Embedding。确认服务可以处理这些内容，并留意调用费用。当前上传接口一次读取整个文件，建议在本机用可信的小文件试跑。

### 2. 启动并检查服务

```bash
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

打开 [Swagger UI](http://127.0.0.1:8000/docs)，或在另一个终端运行下面的命令。

```bash
curl -sS http://127.0.0.1:8000/health
```

模板配置下会返回 `{"status":"ok","app":"DocTutor","env":"dev"}`。健康检查只读取应用配置。要验证数据库和 Embedding 服务，请按下方顺序先入库再检索。

## 跑通一次入库与检索

以下示例使用 curl 7.82 或更高版本。**重复使用同一 `doc_id` 会替换这个 ID 下的全部旧块**，试跑时请选用未占用的 ID。文件名不参与替换判断。

### 1. 提交 Markdown

示例包含两节，第二节有一段 SQL。设置 `overlap=0` 可以单独观察每一节的内容。

```bash
curl -sS http://127.0.0.1:8000/rag/ingest --json @- <<'JSON'
{
  "doc_id": "demo-hnsw",
  "content": "# 索引\n\nHNSW 是一种向量索引。\n\n## 查询参数\n\n```sql\nSET hnsw.ef_search = 80;\n```",
  "overlap": 0
}
JSON
```

```json
{"doc_id":"demo-hnsw","chunks_inserted":2}
```

### 2. 只查含代码的块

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

上例只有一块含代码。检查 `hits[0].heading_path` 是否为 `索引 > 查询参数`，以及 `content` 中是否包含 `SET hnsw.ef_search = 80;`。`distance` 是余弦距离，越小越相近，具体数值取决于模型。接口直接返回检索到的块。

### 3. 关键词检索

关键词检索适合查找参数名、报错信息、版本号等精确标识符。它不调用 Embedding，只按 PostgreSQL 全文相关度排序，`score` 越大越相关。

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

响应格式与向量检索相同，但命中里使用 `score` 而不是 `distance`。当前使用 PostgreSQL `simple` 配置，会把 `.`、`_`、`/`、`-` 转成空格后再匹配，因此 `ef_search` 这类标识符可以命中；中文按连续词组匹配，拆词能力有限，例如文档中是“中文分词怎么配置”，单独搜索“配置”可能没有结果。

### 4. 上传本地文件

在当前目录准备一份 `index.xlsx`，可以用[双工作表示例](docs/rag.md#先观察两个文件)生成。也可以在 Swagger UI 中选择文件。文件上传使用 `multipart/form-data`，每次提交一个 `file`。

```bash
curl -sS http://127.0.0.1:8000/rag/ingest/file \
  --form-string 'doc_id=demo-sheet' \
  --form-string 'overlap=0' \
  -F 'file=@index.xlsx'
```

响应包含 `doc_id`、`chunks_inserted`、`filename`、`source_type`、`parser_name` 和 `metadata`。再次调用 `/rag/search` 时使用 `demo-sheet`，省略 `has_code` 即可检索表格正文。

## 接口速查

| 方法与路径 | 必填参数 | 可选参数与默认值 |
| --- | --- | --- |
| `GET /health` | 无 | 无 |
| `POST /rag/ingest` | JSON 中的 `doc_id`、`content` | `max_len=800`、`overlap=100` |
| `POST /rag/ingest/file` | 表单中的 `doc_id`、`file` | `max_len=800`、`overlap=100` |
| `POST /rag/search` | JSON 中的 `doc_id`、`query` | `top_k=5`、`has_code=null` |
| `POST /rag/search/keyword` | JSON 中的 `doc_id`、`query` | `top_k=5`、`has_code=null` |

- `max_len` 范围为 100–4000 字符，`overlap` 范围为 0–500 字符。超长表格按行分组并重发表头与分隔行；单行超长的表格块、代码块、列表和重叠内容仍可能让最终块超过 `max_len`。
- `top_k` 范围为 1–20。`has_code` 为 `true` 时只查含代码围栏的块，`false` 时只查不含围栏的块，省略或传 `null` 时两类都查。
- 向量检索和关键词检索的命中都包含 `id`、`heading_path`、`section_index`、`chunk_index`、`has_code`、`content`；向量检索额外返回 `distance`，关键词检索额外返回 `score`。
- 文件扩展名忽略大小写。支持 UTF-8 的 `.txt`、`.md`、`.markdown`，以及 `.docx`、`.xlsx`、`.html`、`.htm` 和文本型 `.pdf`。旧版 `.doc`、`.xls` 和扫描件 OCR 暂未支持。

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| `400`，`error.code` 为 `empty_document`、`invalid_encoding` 或 `invalid_document` | 检查有效正文、TXT 或 Markdown 的 UTF-8 编码和文件是否损坏。只有 frontmatter 的 Markdown 也会被拒绝。 |
| `400`，`encrypted_pdf` 或 `pdf_no_text` | 先解除 PDF 加密，或对扫描件进行 OCR。当前使用 pypdf 提取文字。 |
| `415`，`unsupported_file_type` | 检查文件的最后一个扩展名。旧版 Office 文件请先另存为受支持的格式。 |
| `422`，响应中有 `detail` | 按 `detail[].loc` 检查参数名、范围，以及 JSON 和表单是否用对。 |
| `/health` 正常，首次检索却报数据库错误 | 新库先执行一次入库。检索不会建表、启用扩展或补全文索引列；已有旧表也要先入库一次触发 `init_db()`。 |
| 关键词检索搜不到中文词 | 当前使用 PostgreSQL `simple` 配置，中文按连续词组匹配，拆词能力有限。精确英文标识符如 `ef_search`、`doc_chunk` 可以匹配，完整中文句子通常可以匹配。 |
| 更换模型后向量维度不匹配 | 修改 `EMBED_DIM` 不会改变已有列的维度。先准备匹配的表结构，再用新模型重新嵌入文档。 |
