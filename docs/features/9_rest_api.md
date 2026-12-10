# REST API cho agent

> Port từ dự án `ecom_final`, chỉ giữ phần blog và bình luận (không có sản phẩm, đánh giá, bản dịch, DEMO_MODE).

MCP server cho Claude/agent (bọc API này thành tool) nằm ở `mcp_server/`, xem `mcp_server/README.md`. Quy trình mẫu
và quy tắc an toàn cho agent: [`10_agent_workflows.md`](10_agent_workflows.md).

Code nằm ở app `App_Api`. Mọi URL có prefix `/api/v1/`.

| Method | Path | Mô tả |
|---|---|---|
| GET | `/api/v1/me/` | Kiểm tra token: username, group, danh sách quyền |
| GET | `/api/v1/schema/` | OpenAPI 3 (YAML; thêm `?format=json` để lấy JSON). Công khai từ 10/12/2026 |
| GET | `/api/v1/docs/` | Swagger UI. Công khai từ 10/12/2026 để agent đọc trước khi có token; nút **Authorize** nhập `Token <key>` để thử. Gọi API vẫn cần token |

Endpoint theo nhóm:
- Blog (chủ đề, bài nháp, nội dung, ảnh, xuất bản/hẹn giờ): [9b_rest_api_blog.md](9b_rest_api_blog.md)
- Bình luận: [9c_rest_api_moderation.md](9c_rest_api_moderation.md)

## 1. Tạo agent và token

Mỗi agent dùng một user riêng (vd. `agent-blog`), **không** dùng tài khoản `quanly`.

### Cách 1: trang quản lý **Agent / API** (`/quan-ly/agent-api/`)

Trang này chỉ tài khoản `quanly` vào được. Nếu menu chưa hiện mục này, bật `show_api` trong cấu hình menu quản lý
(Django admin › Quanly menu config).

- **Agent**: tạo agent mới, chọn khả năng (Viết blog → group `api_blog_writer`; Trả lời bình luận → `api_moderator`;
  Xuất bản bài viết → quyền `App_Post.publish_post`). Token chỉ hiện **một lần**, trong hộp thoại có sẵn hai dòng
  `BLOG_API_BASE_URL=…` và `BLOG_API_TOKEN=…` để dán vào cấu hình MCP. Từ đây cũng xoay vòng token, khoá hoặc mở
  lại agent.
- **Chờ duyệt**: danh sách bài nháp do agent tạo; xem trước và xuất bản ngay ở đây.
- **Nhật ký**: các request ghi của agent.

### Cách 2: lệnh trên server

```bash
# 1. Tạo/cập nhật các group quyền (chạy lại bao nhiêu lần cũng được)
python manage.py setup_api_groups

# 2. Tạo user agent, gán group, in token (token chỉ hiện MỘT lần)
python manage.py create_agent_token agent-blog --groups api_blog_writer

# Gán thêm group cho user đã có (không in lại token)
python manage.py create_agent_token agent-blog --groups api_moderator

# Mất token hoặc nghi lộ: xoay vòng (token cũ hết hiệu lực ngay)
python manage.py create_agent_token agent-blog --rotate
```

- User do lệnh tạo **không có mật khẩu** đăng nhập được, chỉ dùng token.
- Lệnh từ chối `quanly`, user staff/superuser và group chưa tồn tại.
- Thu hồi hẳn: khoá agent ở trang Agent / API, xoá token trong Django admin (`Auth Token › Tokens`) hoặc tắt
  `is_active` của user.

## 2. Gọi API

Gửi token trong header `Authorization: Token <key>`:

```bash
export API=https://<domain>/api/v1
export TOKEN=<token>

curl -s -H "Authorization: Token $TOKEN" $API/me/
```

```json
{
  "id": 12,
  "username": "agent-blog",
  "is_manager": false,
  "groups": ["api_blog_writer"],
  "permissions": ["App_Post.add_post", "App_Post.change_post", "App_Post.view_post", "..."],
  "can_publish_post": false
}
```

```bash
# Tải OpenAPI cho agent/MCP server đọc
curl -s -H "Authorization: Token $TOKEN" "$API/schema/?format=json" -o openapi.json
```

Mã lỗi thường gặp:

| Mã | Khi nào |
|---|---|
| 401 | Không gửi token hoặc token sai (header `WWW-Authenticate: Token`) |
| 403 | Đã xác thực nhưng thiếu quyền (vd. agent chỉ có `api_moderator` tạo bài, hoặc publish khi chưa được cấp) |
| 405 | Sai method (vd. `POST /me/`, `DELETE /posts/{id}/`) |
| 413 | File upload vượt giới hạn của website |
| 429 | Vượt giới hạn tốc độ: chờ theo header `Retry-After` |

Quy ước chung: JSON; phân trang `?page=&page_size=` (mặc định 20, tối đa 100), response dạng
`{"count", "next", "previous", "results"}`; lỗi validate dạng `{"field": ["message"]}`.

## 3. Group và quyền

Quyền là Django permission chuẩn (`<app>.<action>_<model>`). Group do `setup_api_groups` tạo (định nghĩa ở
`App_Api/groups.py`). **Không group nào có quyền delete hay publish.**

| Group | Quyền |
|---|---|
| `api_blog_writer` | add/change/view `Post`, `PostContent`, `PostPhoto`; view `Subject`, `SubSubject` |
| `api_moderator` | view/change `Comment`; add/view `Reply`; view `Post` |

Quyền xuất bản `App_Post.publish_post` ("Có thể xuất bản bài viết") cấp riêng cho từng agent khi thật sự muốn agent
tự xuất bản. Mặc định agent chỉ tạo **nháp**, người duyệt xuất bản ở trang quản lý. Cấp bằng khả năng "Xuất bản bài
viết" ở trang Agent / API, hoặc Django admin › Users › User permissions.

Cách kiểm tra quyền (`App_Api/permissions.py`):

- `ApiModelPermissions`: như `DjangoModelPermissions` nhưng **GET cũng cần quyền `view_<model>`**, nên agent chỉ đọc
  được model được cấp.
- `CanPublishPost`: cho action publish/unpublish.
- Tài khoản quản lý `quanly` (nhận diện bằng username, `App_Api/access.py`) có mọi quyền.

## 4. Giới hạn tốc độ

- 120 request/phút mỗi user (biến môi trường `API_THROTTLE_USER`, vd. `300/min`).
- Request có upload ảnh bị giới hạn thêm 30/phút (`API_THROTTLE_UPLOAD`).

Bộ đếm nằm trong cache Django (mặc định là bộ nhớ của từng tiến trình: chạy nhiều worker gunicorn thì giới hạn thực tế
nhân theo số worker).

## 5. Nhật ký (audit log)

Mọi request ghi (POST/PUT/PATCH/DELETE) dưới `/api/`, kể cả request bị từ chối, được ghi vào `ApiAuditLog`: user,
username, method, path, loại/ID đối tượng, mã trạng thái, IP, thời điểm. Xem ở trang Agent / API › Nhật ký hoặc Django
admin › REST API › Nhật ký API (chỉ đọc). Nhật ký vẫn giữ username khi user agent bị xoá.

## 6. Swagger UI

Đăng nhập website (vd. tài khoản `quanly`), mở `/api/v1/docs/`. Swagger dùng phiên đăng nhập (Session) để gọi thử;
muốn thử với quyền của agent thì bấm **Authorize** › `tokenAuth` › nhập `Token <key>`. Swagger UI tải JS/CSS từ CDN
jsDelivr (mặc định của drf-spectacular).

## 7. Thay đổi kèm theo ở bài viết

API cần trạng thái nháp, nên model `Post` có thêm (migration `App_Post/0003_post_status_published_at.py`):

- `status` (`draft`/`published`) và `published_at` (đổi tên từ `display_at`). Mọi bài đã có được chuyển thành
  `published`, `published_at` lấy từ `created_at`.
- `external_id`: mã do agent đặt, chống tạo trùng.
- Quyền `publish_post`.
- Trang công khai, trang chủ, sitemap, `llms.txt` chỉ hiện bài đã xuất bản và đã tới giờ (`Post.objects.published()`).
  `quanly` xem trước được bài nháp (trang bài có dải báo "Bản nháp" / "Hẹn giờ").
- Form bài viết ở trang quản lý có chọn Nháp/Xuất bản và ngày đăng; danh sách bài lọc được theo trạng thái. Bài mới
  tạo ở trang quản lý mặc định là nháp.
- `PostContent` luôn được lọc HTML (`App_Core/html_sanitize.py`) khi lưu, kể cả nội dung từ CKEditor.

## 8. Ghi chú kỹ thuật

- Cấu hình: `REST_FRAMEWORK`, `SPECTACULAR_SETTINGS`, `API_MAX_IMAGE_BYTES` trong `Project/settings.py`.
- Xác thực: `TokenAuthentication` (đứng đầu, để thiếu token trả 401) và `SessionAuthentication` (Swagger; request ghi
  bằng Session phải có CSRF token).
- Chỉ bật `JSONRenderer` (không có Browsable API); dùng Swagger để thử.
- `PageViewMiddleware` không đếm lượt truy cập `/api/` và không coi `/api/`, `/quan-ly/agent-api/` là đường dẫn dò
  quét.
- Thử trên máy mà không đụng DB thật: đặt `SQLITE_PATH=/đường/dẫn/bản-sao.sqlite3` (và để trống `POSTGRES_DB`) trước
  `manage.py migrate` / `runserver`.
