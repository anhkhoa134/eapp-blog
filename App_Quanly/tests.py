from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from App_Account.models import Profile
from App_Core.models import Contact, PageView
from App_Post.models import Comment, Post, PostContent, Subject, SubSubject


class QuanlyBlogTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='quanly',
            email='quanly@example.com',
            password='Password123!',
            is_staff=True,
        )
        self.profile, _ = Profile.objects.get_or_create(user=self.user)
        self.client.force_login(self.user)

        self.subject = Subject.objects.create(title='Công nghệ')
        self.subsubject = SubSubject.objects.create(subject=self.subject, title='Python')
        self.post = Post.objects.create(
            subject=self.subject,
            subsubject=self.subsubject,
            title='Bài viết đầu tiên',
            description='Mô tả ngắn',
        )
        PostContent.objects.get_or_create(post=self.post, defaults={'content': '<p>Nội dung</p>'})

        self.reader = User.objects.create_user(
            username='reader1',
            email='reader1@example.com',
            password='Password123!',
        )
        Profile.objects.get_or_create(user=self.reader)
        self.comment = Comment.objects.create(post=self.post, user=self.reader, content='Hay quá')
        self.contact1 = Contact.objects.create(
            name='Nguyễn Văn A',
            phone='0901234567',
            email='a@example.com',
            message='Cần tư vấn',
            is_read=False,
        )
        self.contact2 = Contact.objects.create(
            name='Trần Thị B',
            phone='0907654321',
            email='b@example.com',
            message='Hỏi bài viết',
            is_read=True,
        )
        PageView.objects.create(path='/', view_count=120)

    def test_quanly_redirects_to_post_view(self):
        resp_legacy = self.client.get('/quanly/')
        self.assertEqual(resp_legacy.status_code, 302)
        self.assertEqual(resp_legacy['Location'], reverse('quanly:post_view'))

        resp_root = self.client.get('/quan-ly/')
        self.assertEqual(resp_root.status_code, 302)
        self.assertEqual(resp_root['Location'], reverse('quanly:post_view'))

    def test_sidebar_hides_ecommerce_menus(self):
        response = self.client.get(reverse('quanly:post_view'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')

        for expected in ('Bài viết', 'Chủ đề', 'Bình luận', 'Liên hệ', 'Email marketing', 'Thông tin tài khoản', 'Truy cập'):
            self.assertIn(expected, html)

        for hidden in ('Bán hàng', 'Sản phẩm', 'Biến thể', 'Đơn hàng', 'Khách hàng', 'Thanh toán', 'Tìm nhanh sản phẩm'):
            self.assertNotIn(hidden, html)

    def test_sortable_lists_render_successfully(self):
        endpoints = [
            (reverse('quanly:post_list'), 'title'),
            (reverse('quanly:subject_list'), 'post_count'),
            (reverse('quanly:subsubject_list'), 'title'),
            (reverse('quanly:comment_list'), 'created_at'),
            (reverse('quanly:contact_list'), 'name'),
            (reverse('quanly:email_list'), 'email'),
            (reverse('quanly:view_list'), 'view_count'),
        ]
        for url, sort_key in endpoints:
            resp = self.client.get(f'{url}?sort={sort_key}', HTTP_HX_REQUEST='true')
            self.assertEqual(resp.status_code, 200, f'Failed on {url}')

    def test_contact_badge_and_bulk_delete(self):
        badge_resp = self.client.get(reverse('quanly:contact_badge'))
        self.assertEqual(badge_resp.status_code, 200)
        self.assertContains(badge_resp, '1')

        modal_resp = self.client.get(
            reverse('quanly:bulk_delete_contacts'),
            {'contact_ids': [self.contact1.id, self.contact2.id]},
        )
        self.assertEqual(modal_resp.status_code, 200)
        self.assertContains(modal_resp, self.contact1.name)

        del_resp = self.client.post(
            reverse('quanly:bulk_delete_contacts'),
            {'contact_ids': [self.contact1.id]},
        )
        self.assertEqual(del_resp.status_code, 204)
        self.assertFalse(Contact.objects.filter(id=self.contact1.id).exists())
        self.assertTrue(Contact.objects.filter(id=self.contact2.id).exists())

    def test_send_marketing_email_prefill_and_post(self):
        get_resp = self.client.get(
            reverse('quanly:send_marketing_email'),
            {'recipients': ['reader1@example.com', 'invalid-email']},
        )
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'reader1@example.com')
        self.assertNotContains(get_resp, 'invalid-email')

        post_resp = self.client.post(
            reverse('quanly:send_marketing_email'),
            {
                'subject': 'Bản tin mới',
                'recipients': 'reader1@example.com',
                'message': 'Xin chào độc giả!',
            },
        )
        self.assertEqual(post_resp.status_code, 204)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['reader1@example.com'])

    def test_profile_quanly_validation_and_save(self):
        bad_resp = self.client.post(reverse('quanly:profile_quanly'), {
            'fullname': '',
            'phone': '123',
            'address': '',
            'email': 'not-an-email',
        })
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, 'Chưa lưu. Kiểm tra lại thông tin bên dưới.')

        ok_resp = self.client.post(reverse('quanly:profile_quanly'), {
            'fullname': 'Admin Blog',
            'phone': '0912345678',
            'address': 'Hà Nội',
            'email': 'admin-new@example.com',
            'gender': 'Nam',
            'note': 'Quản trị viên blog',
        })
        self.assertEqual(ok_resp.status_code, 302)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.email, 'admin-new@example.com')
        self.assertEqual(self.profile.fullname, 'Admin Blog')
