from django import template
from django.http import QueryDict
from django.utils.html import format_html
from django.utils.translation import gettext as _
from App_Post.models import Subject
from App_Product.models import Category

register = template.Library()

################## tags ##################
# @register.inclusion_tag("partials/menu.html")
# def menu_top():
#     categories = Category.objects.all()
#     return {'categories':categories}

# @register.inclusion_tag("partials/menu_bottom.html")
# def menu_bottom():
#     subjects = Subject.objects.all()
#     return {'subjects':subjects}

# @register.inclusion_tag("partials/menu_top_post.html")
# def menu_top_post():
#     subjects = Subject.objects.all().order_by('id')
#     return {'subjects':subjects}

# @register.inclusion_tag("partials/menu_bottom_post.html")
# def menu_bottom_post():
#     subjects = Subject.objects.all().order_by('id')
#     return {'subjects':subjects}


@register.simple_tag
def your_custom_tag():
    return {'key': 'value'}

# {% load custom_tags %}
# {% your_custom_tag as custom_context %}
# {{ custom_context.key }}


################## filters ##################
# Lấy URL hiện tại, bỏ đi dấu / ở trước và sau URL đó
@register.filter
def strip_slashes(value):
    if isinstance(value, str):
        return value.strip('/')
    return value


@register.simple_tag(takes_context=True)
def sort_th(context, key, label, css_class='', url=None, target=None, swap='outerHTML', state=None):
    """Tiêu đề cột bấm để sắp xếp. Cần 'table_sort' trong context (App_Quanly/table_sort.py)."""
    state = state or context.get('table_sort') or {}
    col = (state.get('columns') or {}).get(key)
    request = context.get('request')
    if col is None or request is None:
        return format_html('<th class="{}">{}</th>', css_class, label)

    first = '-' if col.desc_first else ''
    if state.get('key') != key:
        next_sort, aria = first + key, 'none'
    else:
        current = '-' if state.get('desc') else ''
        aria = 'descending' if current else 'ascending'
        next_sort = (('' if first else '-') + key) if current == first else None

    base, _sep, base_query = (url or context.get('URL_name') or request.path).partition('?')
    params = request.GET.copy()
    for name, values in QueryDict(base_query).lists():
        params.setlist(name, values)
    sort_param = state.get('param', 'sort')
    params.pop(state.get('page_param', 'page'), None)
    params.pop(sort_param, None)
    if next_sort:
        params[sort_param] = next_sort
    href = f'{base}?{params.urlencode()}'
    icon = {'ascending': 'bi-caret-up-fill', 'descending': 'bi-caret-down-fill'}.get(aria, 'bi-chevron-expand')
    classes = f"{css_class} th-sortable{' is-sorted' if aria != 'none' else ''}".strip()
    inner = format_html('<span>{}</span><i class="th-sort-icon bi {}" aria-hidden="true"></i>', label, icon)

    target = target or context.get('target_container_id')
    if target:
        control = format_html(
            '<button type="button" class="th-sort" hx-get="{}" hx-target="{}" hx-swap="{}" title="{}">{}</button>',
            href, target, swap, _('Sắp xếp'), inner,
        )
    else:
        control = format_html('<a class="th-sort" href="{}" title="{}">{}</a>', href, _('Sắp xếp'), inner)
    return format_html('<th class="{}" aria-sort="{}">{}</th>', classes, aria, control)


@register.simple_tag(takes_context=True)
def sort_hidden_input(context, param='sort'):
    """Giữ sắp xếp hiện tại khi submit form lọc."""
    request = context.get('request')
    value = request.GET.get(param, '') if request else ''
    return format_html('<input type="hidden" name="{}" value="{}">', param, value) if value else ''

# {% load custom_tags %}
# <p>URL hiện tại: {{ request.path|strip_slashes }}</p>

##### trong template.html
# URL hiện tại: {{ request.get_full_path }} # giống cái trên
# Path: {{ request.path }}
# URL đầy đủ: {{ request.build_absolute_uri }}
# Query string: {{ request.META.QUERY_STRING }}
# Lấy domain: https://{{ request.get_host }}

##### trong views.py
# from django.http import HttpResponse
# 'url':request.get_host(),
# 'full_url':request.build_absolute_uri('/'),

@register.filter
def remove_commas(value): # bỏ dấu ,
    try:
        return int(value.replace(',', ''))
    except (ValueError, AttributeError):
        return value
    
    
@register.filter
def remove_percent(value): # bỏ dấu % và .
    try:
        return int(value.replace('%', '').replace('.', '')) / 100
    except (ValueError, AttributeError):
        return value
    
    
@register.filter
def percentage(value): # thêm dấu %
    try:
        value = float(value)
        return f"{value}%"
    except (ValueError, TypeError):
        return value
    
@register.filter
def thousands_separator(value): # thêm dấu . phân cách phần nghìn
    try:
        value = float(value)
        return f"{value:,.0f}"
    except (ValueError, TypeError):
        return value
    
@register.filter(name='zip_two')
def zip_two_lists(a, b):
    return zip(a, b)

@register.filter
def intcomma(value):
    """
    Custom intcomma filter to format integers with comma as thousands separator.
    Example: 1234567 -> '1,234,567'
    """
    try:
        value = int(value)
        return f"{value:,}"
    except (TypeError, ValueError):
        return value  # Return original value if it's not an integer
# <p>Giá sản phẩm: {{ product.price|intcomma }} VND</p>

@register.filter
def discount_percent(price, price_sale):
    try:
        price = float(price)
        price_sale = float(price_sale)
        if price <= 0 or price_sale <= 0 or price_sale >= price:
            return 0
        return (1 - (price_sale / price)) * 100
    except (TypeError, ValueError, ZeroDivisionError):
        return 0

# Hiển thị ký tự a,b,c... tương ứng với số index
@register.filter
def chr_from_index(value):
    try:
        return chr(ord('a') + int(value))
    except:
        return ''

# Điều kiện với ký tự bắt đầu
@register.filter
def startswith(text, prefix):
    return str(text).startswith(prefix)

# Truncate text vẫn giữ nguyên HTML
@register.filter
def truncate_html(value, max_length=100):
    soup = BeautifulSoup(value, "html.parser")
    text = soup.get_text()
    truncated = text[:max_length].rstrip() + "..."
    return truncated
