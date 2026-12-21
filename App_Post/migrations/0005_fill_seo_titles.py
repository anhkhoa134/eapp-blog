"""Điền tiêu đề SEO (≤ 60 ký tự) cho 7 bài có tiêu đề dài, đã duyệt ngày 21/12/2026 (SEO-06).

Chỉ điền khi bài còn để trống seo_title, nên không ghi đè tiêu đề đã sửa tay.
"""
from django.db import migrations

SEO_TITLES = {
    'thiet-ke-landing-page-chuyen-doi-cao-cho-dich-vu-va-cua-hang-nho-nam-2026-cau-truc-7-khoi-giup-tang-ty-le-khach-de-lai-thong-tin':
        'Landing page chuyển đổi cao cho shop nhỏ: 7 khối cần có',
    'nen-chay-google-ads-hay-facebook-ads-cho-cua-hang-nho-nam-2026-cach-phan-bo-ngan-sach-tu-35-trieuthang-de-ra-don-that':
        'Google Ads hay Facebook Ads cho shop nhỏ 2026?',
    'cach-doc-bao-cao-doanh-thu-va-loi-nhuan-rong-cho-chu-shop-ban-le-5-chi-so-can-xem-moi-tuan-de-khong-lai-gia-lo-that':
        'Đọc báo cáo doanh thu, lợi nhuận: 5 chỉ số mỗi tuần',
    'checklist-toi-uu-seo-aeo-va-geo-cho-website-doanh-nghiep-nam-2026-cach-len-top-google-va-duoc-ai-trich-dan':
        'Checklist SEO, AEO, GEO cho website doanh nghiệp 2026',
    'cach-chon-phan-mem-quan-ly-ban-hang-pos-cho-quan-ca-phe-va-cua-hang-nho-nam-2026-tranh-lang-phi-chi-phi-an':
        'Chọn phần mềm POS cho quán cà phê, cửa hàng nhỏ 2026',
    'tim-10-doanh-nghiep-dong-hanh-cung-eapp-erp-mien-phi-nam-dau-chiet-khau-30-tu-nam-thu-2':
        'eApp ERP: miễn phí năm đầu cho 10 doanh nghiệp',
    'eapp-reader-doc-file-csv-excel-json-pdf-ngay-tren-trinh-duyet-khong-tai-len-may-chu':
        'eApp Reader: đọc CSV, Excel, JSON, PDF trên trình duyệt',
}


def fill(apps, schema_editor):
    Post = apps.get_model('App_Post', 'Post')
    for slug, title in SEO_TITLES.items():
        Post.objects.filter(slug=slug, seo_title='').update(seo_title=title)


def unfill(apps, schema_editor):
    Post = apps.get_model('App_Post', 'Post')
    for slug, title in SEO_TITLES.items():
        Post.objects.filter(slug=slug, seo_title=title).update(seo_title='')


class Migration(migrations.Migration):
    dependencies = [('App_Post', '0004_post_seo_title')]
    operations = [migrations.RunPython(fill, unfill)]
