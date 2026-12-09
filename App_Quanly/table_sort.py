"""Sắp xếp bảng quản lý bằng cách bấm vào tiêu đề cột (dùng chung cho mọi bảng).

View khai báo các cột có thể sắp xếp, gọi ``sort_table`` trước khi phân trang,
template dùng ``{% sort_th 'key' 'Nhãn' %}`` (templatetags/custom_tags.py) cho tiêu đề cột.

Query string: ``?sort=price`` (tăng dần) / ``?sort=-price`` (giảm dần).
Bấm lần 1 → chiều mặc định của cột, lần 2 → đảo chiều, lần 3 → bỏ sắp xếp.

Các loại cột:
- ``text``   : chuỗi, so sánh kiểu tiếng Việt (a < ă < â < b ... d < đ, không phân biệt
               hoa/thường, dấu thanh chỉ xét khi trùng chữ) và "tự nhiên" với số lẫn trong
               chữ ("Áo 2" < "Áo 10", "SP-9" < "SP-100", "64GB" < "128GB"). Sắp xếp trong
               Python vì SQLite/PostgreSQL không đảm bảo thứ tự tiếng Việt.
- ``number`` : số (giá, tồn kho, đếm...), sắp xếp trong DB.
- ``date``   : ngày/giờ, sắp xếp trong DB, bấm lần đầu là mới nhất trước.
- ``bool``   : đúng/sai, sắp xếp trong DB, bấm lần đầu là "có" trước.
- ``choice`` : trường có choices, theo thứ tự khai báo choices (vd. trạng thái đơn hàng).

Giá trị rỗng/NULL luôn nằm cuối, dù tăng hay giảm.
"""

import re
import unicodedata
from datetime import date, datetime
from urllib.parse import urlencode

from django.db.models import Case, F, IntegerField, Value, When
from django.db.models.expressions import BaseExpression

SORT_PARAM = 'sort'
KINDS = ('text', 'number', 'date', 'bool', 'choice')


class Col:
    """Một cột có thể sắp xếp.

    ``fields``: tên trường / lookup ('category__name') / annotation / biểu thức
    (Coalesce(...)). Nhiều trường = sắp theo trường đầu, trùng thì xét trường sau.
    Với danh sách Python (không phải QuerySet), mỗi field là key của dict, tên thuộc
    tính, hoặc hàm nhận một dòng và trả về giá trị.
    """

    def __init__(self, *fields, kind='text', desc_first=None, choices=None):
        if kind not in KINDS:
            raise ValueError(f'kind phải là một trong {KINDS}')
        self.fields = fields
        self.kind = kind
        self.desc_first = kind in ('date', 'bool') if desc_first is None else desc_first
        self.choices = choices


# ---------------------------------------------------------------- khoá so sánh

_TONE_MARKS = {'̀', '́', '̃', '̉', '̣'}  # huyền, sắc, ngã, hỏi, nặng
_TONE_RANK = {'': 0, '̀': 1, '̉': 2, '̃': 3, '́': 4, '̣': 5}
_ALPHABET = 'aăâbcdđeêfghijklmnoôơpqrstuưvwxyz'
_LETTER_RANK = {ch: i for i, ch in enumerate(_ALPHABET)}
_CHUNK_RE = re.compile(r'(\d+)')


def _letter_key(text):
    """(khoá chính theo bảng chữ cái tiếng Việt, khoá phụ theo dấu thanh)."""
    primary, tones = [], []
    for ch in unicodedata.normalize('NFD', text.casefold()):
        if ch in _TONE_MARKS:
            if tones:
                tones[-1] = _TONE_RANK[ch]
            continue
        if unicodedata.combining(ch) and primary:
            # Dấu tạo chữ (ă, â, ê, ô, ơ, ư): ghép lại vào chữ cái đứng trước.
            base = primary[-1][1] + ch
            letter = unicodedata.normalize('NFC', base)
            primary[-1] = (_LETTER_RANK.get(letter, 1000 + ord(letter[0])), base)
            continue
        primary.append((_LETTER_RANK.get(ch, 1000 + ord(ch)) if ch.strip() else 0, ch))
        tones.append(0)
    return tuple(rank for rank, _ in primary), tuple(tones)


def natural_key(value):
    """Khoá so sánh tiếng Việt + số tự nhiên cho một chuỗi."""
    text = str(value).strip()
    chunks = []
    tone_keys = []
    for i, part in enumerate(_CHUNK_RE.split(text)):
        if not part:
            continue
        if i % 2:  # phần số
            chunks.append((0, int(part), ()))
        else:
            primary, tones = _letter_key(part)
            chunks.append((1, 0, primary))
            tone_keys.append(tones)
    return tuple(chunks), tuple(tone_keys), text


def _is_empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _python_key(value, kind):
    if kind == 'text':
        return natural_key(value)
    if kind == 'date' and isinstance(value, datetime):
        return value.timestamp()
    if kind == 'date' and isinstance(value, date):
        return value.toordinal()
    if kind == 'number' and isinstance(value, str):
        cleaned = re.sub(r'[^\d\-]', '', value)
        return int(cleaned) if cleaned.lstrip('-').isdigit() else 0
    return value


# ---------------------------------------------------------------- đọc tham số

def parse_sort(request, columns, param=SORT_PARAM):
    """Trả về (key, desc) từ ?sort=..., hoặc (None, False) nếu không hợp lệ."""
    raw = (request.GET.get(param) or '').strip()
    desc = raw.startswith('-')
    key = raw.lstrip('-')
    if key not in columns:
        return None, False
    return key, desc


def query_params_without_page(request):
    """Query string hiện tại (giữ bộ lọc + sort), bỏ 'page' — dùng cho phân trang."""
    params = request.GET.copy()
    params.pop('page', None)
    return urlencode(params, doseq=True)


# ---------------------------------------------------------------- sắp xếp

class _OrderedByIds:
    """Danh sách lười theo thứ tự id cho Paginator: chỉ truy vấn object của trang đang xem."""

    def __init__(self, queryset, ids):
        self.queryset = queryset
        self.ids = ids

    CHUNK = 500  # giới hạn số tham số pk__in mỗi truy vấn (SQLite)

    def __len__(self):
        return len(self.ids)

    def count(self):
        return len(self.ids)

    def __getitem__(self, index):
        if not isinstance(index, slice):
            return self[index:index + 1][0]
        ids = self.ids[index]
        objects = {obj.pk: obj for obj in self.queryset.filter(pk__in=ids)}
        return [objects[pk] for pk in ids if pk in objects]

    def __iter__(self):
        for start in range(0, len(self.ids), self.CHUNK):
            yield from self[start:start + self.CHUNK]


def _get(row, field):
    if callable(field):
        return field(row)
    if isinstance(row, dict):
        return row.get(field)
    value = row
    for attr in field.split('__'):
        value = getattr(value, attr, None)
        if value is None:
            break
    return value


def _sort_rows(rows, col, desc, getter):
    """Sắp danh sách Python; dòng rỗng ở trường đầu tiên luôn nằm cuối."""
    filled, empty = [], []
    for row in rows:
        (empty if _is_empty(getter(row, col.fields[0])) else filled).append(row)

    def key(row):
        parts = []
        for field in col.fields:
            value = getter(row, field)
            parts.append((1,) if _is_empty(value) else (0, _python_key(value, col.kind)))
        return parts

    filled.sort(key=key, reverse=desc)
    return filled + empty


def _choice_order(queryset, col, field):
    choices = col.choices or queryset.model._meta.get_field(field).choices or []
    whens = [When(**{field: value}, then=Value(i)) for i, (value, _) in enumerate(choices)]
    return Case(*whens, default=Value(len(whens)), output_field=IntegerField())


def _db_order(queryset, col, desc):
    ordering = []
    for field in col.fields:
        expr = _choice_order(queryset, col, field) if col.kind == 'choice' else field
        if not isinstance(expr, BaseExpression):
            expr = F(expr)
        ordering.append(expr.desc(nulls_last=True) if desc else expr.asc(nulls_last=True))
    ordering.append('-pk' if desc else 'pk')  # thứ tự ổn định khi phân trang
    return queryset.order_by(*ordering)


def sort_table(request, rows, columns, param=SORT_PARAM, page_param='page'):
    """Sắp ``rows`` (QuerySet hoặc list) theo ?sort=...

    ``columns``: {'key': Col(...)}. Không có sort hợp lệ → giữ nguyên thứ tự gốc của ``rows``.
    ``param`` / ``page_param``: đổi tên tham số khi một trang có nhiều bảng (vd. 'batch_sort', 'batch_page').
    Trả về (rows đã sắp, đưa thẳng vào Paginator; dict trạng thái đưa vào context là ``table_sort``).
    """
    key, desc = parse_sort(request, columns, param)
    state = {'key': key, 'desc': desc, 'columns': columns, 'param': param, 'page_param': page_param}
    if key is None:
        return rows, state

    col = columns[key]
    if isinstance(rows, list):
        return _sort_rows(rows, col, desc, _get), state

    if col.kind != 'text':
        return _db_order(rows, col, desc), state

    # Cột chữ: chỉ lấy (pk, giá trị) để sắp trong Python, object được nạp theo từng trang.
    values = rows.prefetch_related(None).order_by().values_list('pk', *col.fields)
    seen, unique = set(), []
    for value_row in values:
        if value_row[0] not in seen:  # join qua quan hệ nhiều-nhiều có thể trùng dòng
            seen.add(value_row[0])
            unique.append(value_row)
    names = list(col.fields)
    ordered = _sort_rows(unique, col, desc, lambda row, field: row[1 + names.index(field)])
    return _OrderedByIds(rows, [row[0] for row in ordered]), state
