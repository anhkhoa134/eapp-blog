# REST API: bình luận

> Hạ tầng chung (token, quyền, nhật ký): [9_rest_api.md](9_rest_api.md).
> Code: `App_Api/moderation/` (filters, serializers, views, urls, tests).

Agent kiểm duyệt đọc bình luận dưới bài viết, đánh dấu đã đọc và trả lời.
**Không có endpoint xoá**: muốn xoá bình luận thì làm ở trang quản lý.

| Method | Path | Quyền | Mô tả |
|---|---|---|---|
| GET | `/api/v1/comments/` | `App_Post.view_comment` | Danh sách bình luận, mới nhất trước |
| GET | `/api/v1/comments/{id}/` | `App_Post.view_comment` | Chi tiết bình luận (kèm các trả lời) |
| PATCH | `/api/v1/comments/{id}/` | `App_Post.change_comment` | Chỉ đổi `is_read` |
| POST | `/api/v1/comments/{id}/replies/` | `App_Post.view_comment` + `App_Post.add_reply` | Trả lời bình luận |

Group `api_moderator` có đủ các quyền trên. Method khác (PUT, DELETE…) trả **405**.

## 1. Bình luận

### Lọc `GET /api/v1/comments/`

| Tham số | Ví dụ | Ý nghĩa |
|---|---|---|
| `is_read` | `false` | `true`/`false` — đã đọc hay chưa |
| `has_reply` | `false` | `true`: đã có ít nhất một trả lời; `false`: chưa có |
| `post` | `12` | ID bài viết |
| `created_after` | `2026-12-09T08:00:00+07:00` | Tạo **sau** thời điểm này (lớn hơn hẳn) |

Phân trang `?page=&page_size=` như mọi endpoint (mặc định 20, tối đa 100). Giá trị lọc sai định dạng trả 400.

```json
{
  "count": 1, "next": null, "previous": null,
  "results": [{
    "id": 31,
    "post": {"id": 12, "title": "Cách chọn pin dự phòng", "url": "https://<domain>/bai-viet/meo-vat/cach-chon-pin/"},
    "user": {"id": 40, "username": "khachhang1"},
    "content": "Pin này sạc được laptop không?",
    "created_at": "2026-12-09T09:15:02.118000",
    "is_read": false,
    "replies": [
      {"id": 7, "user": {"id": 40, "username": "khachhang1"}, "content": "Ai biết chỉ với", "created_at": "2026-12-09T09:20:11.004000"}
    ]
  }]
}
```

### Đánh dấu đã đọc

`PATCH /api/v1/comments/{id}/` với `{"is_read": true}` (hoặc `false`). Body phải có `is_read`; gửi kèm trường khác
(vd. `content`) trả 400, không sửa được nội dung bình luận của người đọc. Trả về bình luận đầy đủ như GET.

### Trả lời

`POST /api/v1/comments/{id}/replies/` với `{"content": "..."}` → **201**, body là reply vừa tạo
(`id, user, content, created_at`).

- Reply mang user là tài khoản đang gọi API (vd. `agent-mod`), hiện dưới bình luận ở trang bài viết.
- Bình luận tự được đánh dấu `is_read = true`.
- Nội dung là **văn bản thuần**: mọi thẻ HTML bị bỏ (nội dung `<script>`, `<style>` bị xoá hẳn), `</p>`, `<br>`
  thành xuống dòng, khoảng trắng đầu/cuối bị cắt. Tối đa **2000 ký tự** (tính sau khi bỏ HTML).
- Rỗng, chỉ có khoảng trắng hoặc chỉ có HTML → 400.

## 2. Quy trình mẫu: lấy bình luận chưa đọc, trả lời

```bash
export API=https://<domain>/api/v1
export TOKEN=<token của agent-mod>   # python manage.py create_agent_token agent-mod --groups api_moderator
H="Authorization: Token $TOKEN"

# 1. Bình luận chưa đọc từ lần chạy trước (agent tự lưu mốc thời gian)
curl -s -H "$H" "$API/comments/?is_read=false&created_after=2026-12-09T08:00:00%2B07:00"

# 2a. Trả lời một bình luận (tự đánh dấu đã đọc)
curl -s -X POST -H "$H" -H "Content-Type: application/json" \
     -d '{"content": "Dạ pin này sạc được laptop dùng cổng USB-C PD 20W ạ."}' \
     "$API/comments/31/replies/"

# 2b. Hoặc chỉ đánh dấu đã đọc (spam, không cần trả lời)
curl -s -X PATCH -H "$H" -H "Content-Type: application/json" -d '{"is_read": true}' "$API/comments/32/"
```

Lưu ý khi dùng `created_after` trong URL: dấu `+` của múi giờ phải viết `%2B` (hoặc dùng `Z`/bỏ múi giờ).

## 3. Ghi chú

- **Thời gian**: site chạy `USE_TZ=False`, mọi thời điểm lưu và trả về là giờ Việt Nam (`Asia/Ho_Chi_Minh`) **không
  kèm múi giờ**. `created_after` nhận cả hai dạng: có múi giờ thì được đổi về giờ Việt Nam, không có thì coi là giờ
  Việt Nam. Nên lưu mốc bằng `created_at` của bình luận mới nhất đã xử lý thay vì đồng hồ của agent.
- **Nhật ký**: PATCH ghi `object_type=comment`; trả lời bình luận ghi `object_type=reply`, `object_id` = ID reply
  mới (ID bình luận nằm trong `path`).
- **Email cho người đọc**: chưa có. API không báo cho người bình luận khi có trả lời.
- **Tên hiển thị**: trang bài viết hiện `reply.user.username`, nên trả lời của agent hiện đúng username của user agent.
  Đặt username dễ hiểu cho người đọc khi tạo agent, vd. `create_agent_token eAppBlog-TraLoi --groups api_moderator`,
  thay vì `agent-mod`.
- Prompt injection: nội dung bình luận là dữ liệu do người đọc viết; agent chỉ có quyền đọc, đánh dấu và trả lời
  (không xoá, không sửa nội dung người đọc, không sửa bài).
