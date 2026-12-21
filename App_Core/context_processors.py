import logging

from App_Core.constants import BLOG_AUTHOR_BIO, BLOG_AUTHOR_NAME, BLOG_AUTHOR_URL
from App_Core.forms import ContactForm
from App_Account.models import Profile
from App_Core.models import Contact
from App_Post.models import Subject

logger = logging.getLogger(__name__)


def cart(request):
    # Tên ``cart`` giữ nguyên để không phải sửa settings; site chỉ còn blog, không còn giỏ hàng.
    profile = None
    subjects = []
    form_contact = None
    unread_contacts_count = 0

    try:
        form_contact = ContactForm()

        if request.user.is_authenticated:
            profile = Profile.objects.filter(user=request.user).first()

            if request.user.username == 'quanly':
                unread_contacts_count = Contact.objects.filter(is_read=False).count()

        # order_by('id') để thứ tự chủ đề trên navbar khớp với trang chủ
        subjects = Subject.objects.all().order_by('id')

    except Exception:
        logger.exception("Context processor error")
        form_contact = ContactForm() if not form_contact else form_contact

    return {
        'profile': profile,
        'subjects': subjects,
        'form_contact': form_contact,
        'unread_contacts_count': unread_contacts_count,
        # SEO-12: thông tin tác giả thương hiệu cho byline, hộp tác giả và JSON-LD bài viết
        'blog_author': {'name': BLOG_AUTHOR_NAME, 'url': BLOG_AUTHOR_URL, 'bio': BLOG_AUTHOR_BIO},
    }
