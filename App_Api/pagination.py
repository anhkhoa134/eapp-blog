from rest_framework.pagination import PageNumberPagination


class ApiPageNumberPagination(PageNumberPagination):
    """?page=&page_size= (mặc định 20, tối đa 100)."""
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100
