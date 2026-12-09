# blog-mcp — MCP server cho REST API của eApp Blog

Bọc REST API `/api/v1/` (xem [`docs/features/9_rest_api.md`](../docs/features/9_rest_api.md)) thành các tool
MCP để Claude (Claude Code, Claude Desktop) hoặc agent khác gọi trực tiếp: viết bài blog nháp (kèm nội dung
Markdown/HTML và ảnh), trả lời bình luận của người đọc. Quy trình mẫu và quy tắc an toàn cho agent:
[`docs/features/10_agent_workflows.md`](../docs/features/10_agent_workflows.md).

- SDK Python chính thức `mcp==2.3.0` (`MCPServer` — tên mới của `FastMCP` từ mcp 2.x), `httpx`, chạy qua **stdio**.
- Thư mục độc lập, có `pyproject.toml`/`requirements.txt` riêng — **không** cài vào môi trường Django.
- Server chỉ gọi HTTP tới API; không đọc database, không cần code Django.

## 1. Cài đặt

Python ≥ 3.11.

```bash
cd mcp_server
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # thư viện đã ghim phiên bản
.venv/bin/pip install -e . --no-deps               # lệnh .venv/bin/blog-mcp, chạy được từ mọi thư mục
.venv/bin/pip install -r requirements-dev.txt      # (tuỳ chọn) pytest, respx để chạy test
```

Hoặc với uv: `uv venv .venv && uv pip install --python .venv/bin/python -r requirements-dev.txt -e . --no-deps`.

Thử nhanh (gõ `Ctrl+C` để thoát; server chờ client MCP nói chuyện qua stdin/stdout):

```bash
BLOG_API_BASE_URL=http://127.0.0.1:8000 BLOG_API_TOKEN=<token> .venv/bin/blog-mcp
```

(Không cài `-e .` thì chạy `.venv/bin/python -m blog_mcp` **từ trong** thư mục `mcp_server/`.)

## 2. Tạo token

Trên server Django (mỗi agent một user, không dùng `quanly`):

```bash
python manage.py setup_api_groups
python manage.py create_agent_token agent-blog --groups api_blog_writer api_moderator
```

Hoặc tạo agent và token ở trang quản lý **Agent / API** (`/quan-ly/agent-api/`); hộp thoại token hiện sẵn
hai dòng `BLOG_API_BASE_URL=…` và `BLOG_API_TOKEN=…` để dán vào cấu hình bên dưới.

Token chỉ in **một lần**. Mất/lộ: `create_agent_token agent-blog --rotate`. Quyền xuất bản
(`App_Post.publish_post`) **không** nằm trong group nào — chỉ cấp tay trong Django
admin khi thật sự muốn agent tự xuất bản. Chi tiết: `docs/features/9_rest_api.md` mục 1 và 3.

## 3. Cấu hình

| Biến | Ví dụ | Ghi chú |
|---|---|---|
| `BLOG_API_BASE_URL` | `https://blog.example.com` | Gốc website; có hay không có `/api/v1` ở cuối đều được |
| `BLOG_API_TOKEN` | `9f1c…` | Token từ `create_agent_token` (header `Authorization: Token …`) |

Thiếu biến nào thì server vẫn khởi động, nhưng mọi tool trả lỗi giải thích cách đặt.

### Claude Code

```bash
claude mcp add eapp-blog \
  --env BLOG_API_BASE_URL=https://blog.example.com \
  --env BLOG_API_TOKEN=<token> \
  -- /đường/dẫn/tới/eapp-blog/mcp_server/.venv/bin/blog-mcp
```

Hoặc file `.mcp.json` ở thư mục dự án (đừng commit token — `${BLOG_API_TOKEN}` lấy từ biến môi trường của shell):

```json
{
  "mcpServers": {
    "eapp-blog": {
      "command": "/đường/dẫn/tới/eapp-blog/mcp_server/.venv/bin/blog-mcp",
      "env": {
        "BLOG_API_BASE_URL": "https://blog.example.com",
        "BLOG_API_TOKEN": "${BLOG_API_TOKEN}"
      }
    }
  }
}
```

### Claude Desktop

`~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) hoặc
`%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "eapp-blog": {
      "command": "/đường/dẫn/tới/eapp-blog/mcp_server/.venv/bin/blog-mcp",
      "env": {
        "BLOG_API_BASE_URL": "https://blog.example.com",
        "BLOG_API_TOKEN": "<token>"
      }
    }
  }
}
```

Khởi động lại Claude Desktop, rồi hỏi "gọi whoami" để kiểm tra kết nối và quyền.

## 4. Danh sách tool

| Nhóm | Tool | Endpoint |
|---|---|---|
| Tài khoản | `whoami` | `GET /me/` |
| Blog | `list_subjects` | `GET /subjects/` (gộp mọi trang) |
| | `list_posts` | `GET /posts/` (`status` = draft/scheduled/published, `subject, q, updated_after`) |
| | `get_post` | `GET /posts/{id}/` |
| | `create_post_draft` | `POST /posts/` (có thể kèm `content_markdown`/`content_html`; + `PATCH /posts/{id}/` multipart nếu ảnh là file cục bộ) |
| | `update_post` | `PATCH /posts/{id}/` |
| | `set_post_content` | `PUT /posts/{id}/content/` |
| | `upload_media` | `POST /media/` (multipart `file`) |
| | `publish_post` / `unpublish_post` | `POST /posts/{id}/publish/` / `unpublish/` |
| Bình luận | `list_unread_comments` | `GET /comments/?is_read=false` |
| | `reply_comment` | `POST /comments/{id}/replies/` (+ `PATCH` `is_read=true`) |
| | `mark_comment_read` | `PATCH /comments/{id}/` |

Không có tool xoá (API không có DELETE bài viết/bình luận).

Quy ước:

- **Danh sách** trả `{count, page, next_page, previous_page, results}` (số trang thay vì URL); `page_size` tối đa 100.
- **Ảnh** (`image`, `source`): đường dẫn file cục bộ hoặc URL http(s). Với ảnh chính của bài,
  URL được gửi nguyên dạng `image_url` để server tự tải (server chỉ nhận https, host công khai); file cục bộ được
  upload multipart sau khi tạo. Với `upload_media`, MCP server tự tải URL rồi upload
  (chỉ nhận `Content-Type: image/*`, tối đa 10 MB; token của blog không bị gửi tới host ảnh).
- **Nội dung**: một ngôn ngữ (tiếng Việt), gửi `content_markdown` **hoặc** `content_html`, không cả hai. Server
  lọc HTML theo danh sách cho phép; Markdown hỗ trợ khối code, callout `> [!NOTE]`, link YouTube/Vimeo thành video.
- **Subject bắt buộc** khi tạo bài (lấy id từ `list_subjects`); `external_id` chỉ đặt khi tạo, gửi lại cùng
  `external_id` trả về bài đã có thay vì tạo trùng.
- **Tham số lạ bị từ chối** (vd. `status` cho `update_post`, `translations`) để agent không tưởng nhầm là đã gửi được.
- **Lỗi** trả `is_error` với thông điệp kèm gợi ý: 400 (liệt kê trường sai), 401 (token), 403 (thiếu quyền —
  đừng thử lại, báo người), 404, 429 (`Retry-After`), 5xx/timeout (kiểm tra đã tạo chưa trước khi thử lại).

## 5. Test

```bash
cd mcp_server
.venv/bin/python -m pytest
```

- Mọi tool được test bằng `respx` (mock HTTP): đúng method/path/query/body, phân trang, lỗi.
- `tests/test_integration.py` gọi `/api/v1/me/` thật, chỉ chạy khi có biến môi trường:

  ```bash
  BLOG_API_BASE_URL=http://127.0.0.1:8000 BLOG_API_TOKEN=<token> .venv/bin/python -m pytest tests/test_integration.py
  ```

## 6. Đối chiếu hợp đồng với server thật

Tool được viết theo hợp đồng endpoint trong `blog_mcp/contract.py`. Sau khi deploy/ghép code API, chạy:

```bash
BLOG_API_BASE_URL=http://127.0.0.1:8000 BLOG_API_TOKEN=<token> .venv/bin/python check_contract.py
.venv/bin/python check_contract.py --schema-file openapi.json --json   # từ file schema tải sẵn
```

Script tải `/api/v1/schema/?format=json` và báo:

- `MISSING` — endpoint tool dùng mà schema chưa có;
- `MISMATCH` — có endpoint nhưng thiếu tham số query, trường body, không nhận multipart, hoặc trường chỉ đọc;
- endpoint có trong schema mà chưa tool nào dùng.

Mã thoát: 0 khớp hết, 1 có thiếu/lệch, 2 không tải được schema. Sửa tool gọi endpoint mới thì cập nhật
`contract.py` (test `test_every_tool_is_in_the_contract` sẽ nhắc).
