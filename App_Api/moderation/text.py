"""Chuẩn hoá nội dung trả lời (bình luận/đánh giá) do agent gửi thành văn bản thuần.

Template hiển thị các trường này đã tự escape (``{{ reply.content }}``, ``review.reply_content|linebreaksbr``),
nhưng vẫn loại HTML để khách không thấy thẻ thô và nội dung không mang theo script/link ẩn.
"""
import html
import re

import nh3

from App_Core.html_sanitize import CLEAN_CONTENT_TAGS

# Thẻ khối/xuống dòng: thay bằng "\n" trước khi bỏ thẻ để "<p>a</p><p>b</p>" không thành "ab".
_LINE_BREAK_TAGS = re.compile(r'<br\s*/?>|</(?:p|div|li|h[1-6]|tr|blockquote|pre|ul|ol|table)\s*>', re.I)
_MANY_BLANK_LINES = re.compile(r'\n\s*\n(\s*\n)+')

# Độ dài tối đa của một câu trả lời (ký tự, sau khi bỏ HTML).
REPLY_MAX_LENGTH = 2000


def html_to_plain_text(value):
    """Bỏ mọi thẻ HTML (xoá luôn nội dung <script>, <style>…), giữ chữ và xuống dòng.

    nh3 escape lại ``& < >`` nên phải unescape; lặp vài lần để chuỗi kiểu ``&lt;b&gt;`` không biến thành thẻ thật.
    """
    text = _LINE_BREAK_TAGS.sub('\n', value or '')
    for _ in range(3):
        cleaned = html.unescape(
            nh3.clean(text, tags=set(), clean_content_tags=CLEAN_CONTENT_TAGS, strip_comments=True)
        )
        if cleaned == text:
            break
        text = cleaned
    return _MANY_BLANK_LINES.sub('\n\n', text).strip()
