# REST API: blog

Phần chung (token, group, quyền, nhật ký, Swagger): xem [9_rest_api.md](9_rest_api.md).
Code: `App_Api/blog/` (serializers, views, urls, tests); nghiệp vụ bài viết dùng chung với trang quản lý ở
`App_Post/services.py`; tải ảnh từ URL ở `App_Core/remote_image.py`; Markdown ở `App_Core/markdown.py`.

## Endpoint

Mọi path có prefix `/api/v1/`, cần header `Authorization: Token <key>`.

| Method | Path | Mô tả | Quyền |
|---|---|---|---|
| POST | `media/` | Upload ảnh dùng trong thân bài (multipart `file` hoặc JSON `image_url`), trả `{url, absolute_url, width, height}` | một trong `change_post`, `change_postcontent` |
| GET | `subjects/`, `subjects/{id}/`, `subjects/{id}/subsubjects/` | Chủ đề (kèm chủ đề phụ) | `view_subject` |
| GET | `posts/` | Danh sách, lọc `status`, `subject`, `q`, `updated_after`, `external_id` | `view_post` |
| POST | `posts/` | Tạo bài **nháp** | `add_post` |
| GET | `posts/{id}/` | Chi tiết (kèm `content`) | `view_post` |
| PATCH | `posts/{id}/` | Sửa metadata (JSON hoặc multipart) | `change_post` |
| PUT | `posts/{id}/content/` | Thay nội dung (`content_html` hoặc `content_markdown`) | `change_post` |
| POST | `posts/{id}/photos/` | Thêm ảnh phụ (multipart `photos`, nhiều file, hoặc JSON `image_url`) | `change_post` |
| DELETE | `posts/{id}/photos/{photo_id}/` | Xoá một ảnh phụ (không xoá bài) | `change_post` |
| POST | `posts/{id}/publish/` | Xuất bản / hẹn giờ (body tuỳ chọn `published_at`) | `change_post` + `publish_post` |
| POST | `posts/{id}/unpublish/` | Chuyển về nháp | `change_post` + `publish_post` |

**Không có DELETE bài viết** (`DELETE posts/{id}/` và `PUT posts/{id}/` trả 405). `quanly` có mọi quyền.

Bài viết trả về: `id`, `external_id`, `slug`, `title`, `description`, `status` (`draft`/`published`), `state`
(`draft`/`scheduled`/`published`), `published_at`, `featured`, `author`, `subject`, `subsubject` (`{id, title}`),
`image`, `thumbnail`, `photos` (`[{id, url}]`), `url` (URL công khai, `null` khi chưa hiện), `preview_url`,
`created_at`, `updated_at`; chi tiết có thêm `content` (chuỗi HTML đã làm sạch, `null` khi chưa có).

## Quy trình: upload ảnh → tạo nháp → đặt nội dung → publish

```bash
export API=https://<domain>/api/v1
export TOKEN=<token của agent-blog>
AUTH="Authorization: Token $TOKEN"

# 0. Lấy ID chủ đề
curl -s -H "$AUTH" $API/subjects/

# 1. Upload ảnh cho thân bài -> {"url": "/media/12/django_ckeditor_5/api-....webp", "absolute_url": ..., "width", "height"}
curl -s -H "$AUTH" -F file=@hinh.jpg $API/media/
#    hoặc tải từ URL https công khai:
curl -s -H "$AUTH" -H "Content-Type: application/json" -d '{"image_url": "https://cdn.example.com/a.jpg"}' $API/media/

# 2. Tạo bài nháp (luôn là nháp; subject_id bắt buộc; external_id để gửi lại không tạo trùng).
#    Có thể gửi luôn nội dung bằng content_markdown hoặc content_html.
curl -s -H "$AUTH" -H "Content-Type: application/json" $API/posts/ -d '{
  "external_id": "blog-2026-12-09-sac-nhanh",
  "title": "Sạc nhanh có hại pin không?",
  "description": "Giải thích ngắn gọn",
  "subject_id": 1,
  "content_markdown": "Mở bài\n\n![Sạc](/media/12/django_ckeditor_5/api-....webp)"
}'
#    -> 201 {"id": 57, "state": "draft", "preview_url": ..., "url": null, "content": "<p>Mở bài</p>...", ...}
#    gửi lại cùng external_id -> 200, trả bài 57 (không tạo bài mới)

# Ảnh chính: multipart hoặc "image_url" trong JSON
curl -s -H "$AUTH" -X PATCH -F image=@bia.jpg $API/posts/57/

# 3. Thay nội dung (thay TOÀN BỘ; dùng nguyên "url" từ bước 1 làm src)
curl -s -H "$AUTH" -H "Content-Type: application/json" -X PUT $API/posts/57/content/ -d '{
  "content_html": "<p>Mở bài</p><img src=\"/media/12/django_ckeditor_5/api-....webp\" alt=\"Sạc\">"
}'

# 4. Xuất bản (cần publish_post; agent thường chỉ làm tới bước 3, người duyệt bấm xuất bản ở Agent / API › Chờ duyệt)
curl -s -H "$AUTH" -H "Content-Type: application/json" -X POST $API/posts/57/publish/ -d '{}'
#    hẹn giờ: -d '{"published_at": "2026-12-20T08:00:00+07:00"}' -> "state": "scheduled"
curl -s -H "$AUTH" -X POST $API/posts/57/unpublish/
```

## Quy tắc

- **Tạo mới luôn là nháp**; `status`/`published_at` gửi kèm khi tạo/sửa bị bỏ qua. Đổi trạng thái chỉ qua
  `/publish/` và `/unpublish/` (cần `App_Post.publish_post`; `quanly` có sẵn).
- `state` (chỉ đọc): `draft`, `scheduled` (đã xuất bản nhưng `published_at` ở tương lai) hoặc `published`.
  Nháp và bài hẹn giờ chưa tới giờ không hiện ở trang công khai, trang chủ hay sitemap; `url` (URL công khai) là `null`.
  `preview_url` là trang bài — tài khoản `quanly` xem trước được cả nháp.
- `published_at` là giờ Việt Nam. Gửi kèm múi giờ (`+07:00`, `Z`) thì được đổi đúng sang giờ Việt Nam. Bỏ trống:
  giữ ngày đăng cũ, chưa có thì lấy thời điểm hiện tại. `unpublish` giữ `published_at`.
- **Người không có `publish_post` chỉ sửa được bài nháp** (metadata, nội dung, ảnh phụ): sửa bài đang hiện cũng là
  xuất bản nội dung mới, nên trả 403 — nhờ người duyệt `unpublish` trước.
- **Không có DELETE bài viết** qua API; xoá ở trang quản lý. Xoá ảnh phụ thì được.
- Một ngôn ngữ (tiếng Việt), không có `translations`. Tiêu đề không được trùng, slug lấy theo tiêu đề; trùng slug
  với bài khác cũng bị từ chối. `external_id` chỉ đặt được khi tạo.
- Nội dung: gửi `content_html` **hoặc** `content_markdown` (Markdown CommonMark + bảng + gạch ngang, HTML thô trong
  Markdown bị vô hiệu). Cả hai đều đi qua `App_Core/html_sanitize.py`: `<script>`, `onclick`/`on*`, `javascript:`...
  bị loại. Gửi cả hai cùng lúc trả 400. Khi tạo bài cũng gửi được nội dung; khi sửa (`PATCH`) thì không, dùng
  `PUT posts/{id}/content/`.
- Khối đặc biệt (giống nút trên CKEditor):

  | Khối | Markdown | HTML |
  |---|---|---|
  | Khối code | ` ```python ` … ` ``` ` | `<pre><code class="language-python">…</code></pre>` |
  | Hộp callout | `> [!NOTE]` / `[!TIP]` / `[!IMPORTANT]` / `[!WARNING]` / `[!CAUTION]` ở dòng đầu trích dẫn | `<blockquote class="callout callout-info\|tip\|warning\|danger">…</blockquote>` |
  | Video | Một đoạn chỉ gồm link YouTube/Vimeo | `<figure class="media"><oembed url="https://youtu.be/…"></oembed></figure>` |

  Video chỉ nhận YouTube và Vimeo; server tự dựng iframe chuẩn từ URL (iframe gửi lên bị bỏ), link khác thành link
  thường. Ngôn ngữ code có nhãn: `python`, `javascript`, `html`, `css`, `bash`, `json`, `sql`, `plaintext`.
- Ảnh trong thân bài phải dùng `url` trả về từ `/media/` (dưới `/media/`): khi ảnh bị gỡ khỏi nội dung thì file
  được xoá. Ảnh upload rồi không dùng thì vẫn nằm lại (chưa có job dọn).
- Lọc danh sách: `status=draft|scheduled|published`, `subject=<id>`, `q=` (tiêu đề/mô tả),
  `updated_after=` (ISO 8601, giờ Việt Nam nếu không kèm múi giờ), `external_id=`. Sắp xếp mới sửa trước. Sửa
  nội dung cũng cập nhật `updated_at` của bài.

## Ảnh

- Định dạng JPEG, PNG, WebP, GIF; tối đa 10MB (`API_MAX_IMAGE_BYTES`), phải mở được bằng Pillow. Ảnh được nén sang
  WebP (tối đa 1200px) như ảnh upload ở trang quản lý; GIF động thành ảnh tĩnh.
- Ảnh phụ: `POST /posts/{id}/photos/` multipart `photos` (nhiều file, tối đa 10) hoặc JSON `{"image_url": ...}`.
- `image_url` (ở `/media/`, ảnh chính, ảnh phụ): chỉ `https` cổng 443, phải là tên miền (không nhận IP), mọi địa chỉ
  DNS phân giải ra phải là IP công cộng (chặn loopback, mạng nội bộ, link-local như `169.254.169.254`, ...), kết nối
  thẳng tới IP đã kiểm tra, tối đa 3 lần chuyển hướng (kiểm tra lại mỗi lần), timeout 10 giây
  (`App_Core/remote_image.py`).

## Giới hạn, lỗi, nhật ký

- Ngoài giới hạn 120 request/phút chung, request có upload ảnh (`media/`, `posts/{id}/photos/`, tạo/sửa bài kèm
  file) bị giới hạn thêm 30/phút (`API_THROTTLE_UPLOAD`).
- File vượt giới hạn upload của website (mỗi request hoặc tổng dung lượng project, `UploadLimitMiddleware`) trả
  **413** `{"detail": ...}`.
- Nhật ký API ghi loại/ID đối tượng: `post` (cả khi bị từ chối), `post_photo`, `media` (tên file).
