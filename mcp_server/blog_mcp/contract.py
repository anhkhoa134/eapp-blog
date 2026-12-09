"""Hợp đồng endpoint mà các tool MCP dùng (path tương đối với `/api/v1`).

Đây là nguồn cho `check_contract.py`: so với OpenAPI thật ở `/api/v1/schema/` để biết endpoint/tham số nào chưa có.
Sửa tool nào gọi endpoint mới thì thêm vào đây.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str  # dạng OpenAPI: /posts/{id}/
    tools: tuple[str, ...]
    query: tuple[str, ...] = ()  # tham số query tool gửi (ngoài page/page_size)
    body: tuple[str, ...] = ()  # trường body JSON/multipart tool có thể gửi
    multipart: bool = False  # tool gửi multipart/form-data
    paginated: bool = False  # tool gửi page/page_size
    notes: str = ''


CONTENT_FIELDS = ('content_html', 'content_markdown')

ENDPOINTS: tuple[Endpoint, ...] = (
    Endpoint('GET', '/me/', ('whoami',)),
    # ---- Blog (Phase 2) ----
    Endpoint('POST', '/media/', ('upload_media',), body=('file',), multipart=True),
    Endpoint('GET', '/subjects/', ('list_subjects',), paginated=True),
    Endpoint('GET', '/posts/', ('list_posts',), query=('status', 'subject', 'q', 'updated_after'), paginated=True),
    Endpoint(
        'POST', '/posts/', ('create_post_draft',),
        body=('title', 'description', 'subject_id', 'subsubject_id', 'external_id', 'image_url') + CONTENT_FIELDS,
    ),
    Endpoint('GET', '/posts/{id}/', ('get_post',)),
    Endpoint(
        'PATCH', '/posts/{id}/', ('update_post', 'create_post_draft'),
        body=('title', 'description', 'subject_id', 'subsubject_id', 'image_url', 'image'),
        multipart=True,
        notes='image (multipart) is sent in a second PATCH when the tool gets a local file / URL to upload.',
    ),
    Endpoint('PUT', '/posts/{id}/content/', ('set_post_content',), body=CONTENT_FIELDS),
    Endpoint('POST', '/posts/{id}/publish/', ('publish_post',), body=('published_at',)),
    Endpoint('POST', '/posts/{id}/unpublish/', ('unpublish_post',)),
    # ---- Bình luận (Phase 3) ----
    Endpoint(
        'GET', '/comments/', ('list_unread_comments',),
        query=('is_read', 'post', 'created_after', 'has_reply'), paginated=True,
    ),
    Endpoint('PATCH', '/comments/{id}/', ('mark_comment_read', 'reply_comment'), body=('is_read',)),
    Endpoint('POST', '/comments/{id}/replies/', ('reply_comment',), body=('content',)),
)


def tools_in_contract() -> set[str]:
    return {tool for endpoint in ENDPOINTS for tool in endpoint.tools}
