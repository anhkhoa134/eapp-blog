import json
import logging
import os
from datetime import datetime, timedelta as _timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST
from templated_email import send_templated_mail

from App_Account.models import Profile
from App_Core.constants import LIMIT_PRODUCT_OR_POST, MAX_UPLOAD_SIZE, excluded_usernames
from App_Core.middleware import (
    auto_block_settings,
    client_ip,
    generate_response,
    get_directory_size,
    is_loopback_ip,
    is_protected_ip,
    mark_admin_ip,
    normalize_ip,
)
from App_Core.models import BlockedIP, Contact, IPStat, PageView, SuspiciousAccess
from App_Post.filters import PostFilter
from App_Post.forms import ContentForm, PostForm, PostPhotoForm, SubSubjectForm, SubjectForm
from App_Post.models import Comment, Post, PostContent, PostPhoto, SubSubject, Subject

logger = logging.getLogger(__name__)

from .decorators import quanly_required
from .table_sort import Col, query_params_without_page, sort_table


############################################## App quanly ##############################################
excluded_users_filter = ~Q(username__in=excluded_usernames) & ~Q(username__startswith='quanly_') & ~Q(username__startswith='nhanvien_')

def _profile_form_data(profile, user):
    birthday = profile.birthday.isoformat() if profile.birthday else ''
    return {
        'fullname': profile.fullname or '',
        'phone': profile.phone or '',
        'address': profile.address or '',
        'email': user.email or '',
        'birthday': birthday,
        'gender': profile.gender or '',
        'note': profile.note or '',
    }


def _validate_profile_post(request):
    data = {
        'fullname': (request.POST.get('fullname') or '').strip(),
        'phone': (request.POST.get('phone') or '').strip(),
        'address': (request.POST.get('address') or '').strip(),
        'email': (request.POST.get('email') or '').strip(),
        'birthday': (request.POST.get('birthday') or '').strip(),
        'gender': (request.POST.get('gender') or '').strip(),
        'note': request.POST.get('note') or '',
    }
    errors = {}
    if not data['fullname']:
        errors['fullname'] = 'Nhập họ tên.'
    elif len(data['fullname']) > 50:
        errors['fullname'] = 'Họ tên tối đa 50 ký tự.'

    digits = ''.join(character for character in data['phone'] if character.isdigit())
    if not data['phone']:
        errors['phone'] = 'Nhập số điện thoại.'
    elif len(digits) < 8 or len(digits) > 15:
        errors['phone'] = 'Số điện thoại chưa đúng.'

    if not data['address']:
        errors['address'] = 'Nhập địa chỉ.'
    elif len(data['address']) > 255:
        errors['address'] = 'Địa chỉ tối đa 255 ký tự.'

    if not data['email']:
        errors['email'] = 'Nhập email.'
    else:
        try:
            validate_email(data['email'])
        except ValidationError:
            errors['email'] = 'Email chưa đúng.'

    birthday = None
    if data['birthday']:
        try:
            birthday = datetime.strptime(data['birthday'], '%Y-%m-%d').date()
        except ValueError:
            errors['birthday'] = 'Ngày sinh chưa đúng.'
        else:
            if birthday > datetime.now().date():
                errors['birthday'] = 'Ngày sinh không được ở tương lai.'

    if data['gender'] and data['gender'] not in {'Nam', 'Nữ', 'Khác'}:
        errors['gender'] = 'Giới tính chưa đúng.'

    image = request.FILES.get('image')
    if image:
        extension = os.path.splitext(image.name)[1].lower()
        if extension not in {'.jpg', '.jpeg', '.png', '.webp'}:
            errors['image'] = 'Ảnh chỉ nhận PNG, JPG, WEBP.'

    return data, birthday, image, errors


@quanly_required
def profile_quanly(request):
    profile = Profile.objects.get(user=request.user)
    # Dung lượng toàn bộ Project — quét đĩa tốn thời gian nên cache 10 phút
    uploaded_size = cache.get('project_dir_size')
    if uploaded_size is None:
        uploaded_size = get_directory_size(settings.BASE_DIR)
        cache.set('project_dir_size', uploaded_size, 600)

    if request.method == 'POST':
        data, birthday, image, errors = _validate_profile_post(request)
        if errors:
            return render(request, 'quanly/profile_quanly.html', {
                'profile': profile,
                'form_data': data,
                'form_errors': errors,
                'uploaded_size': uploaded_size,
                'max_upload_size': MAX_UPLOAD_SIZE,
                'Limit_Product_Or_Post': LIMIT_PRODUCT_OR_POST,
                'post_count': Post.objects.count(),
            })

        user = request.user
        user.email = data['email']
        user.save()

        profile.fullname = data['fullname']
        profile.phone = data['phone']
        profile.address = data['address']
        profile.birthday = birthday
        profile.gender = data['gender']
        profile.email = data['email']
        profile.note = data['note']
        if image:
            profile.image = image
        profile.request = request
        profile.save()
        messages.success(request, "Cập nhật Thông tin tài khoản.")
        return redirect('quanly:profile_quanly')

    return render(request, 'quanly/profile_quanly.html', {
        'profile': profile,
        'form_data': _profile_form_data(profile, request.user),
        'form_errors': {},
        'uploaded_size': uploaded_size,
        'max_upload_size': MAX_UPLOAD_SIZE,
        'Limit_Product_Or_Post': LIMIT_PRODUCT_OR_POST,
        'post_count': Post.objects.count(),
    })





############# Customer, Comment #############
@quanly_required
def customer_view(request):
    return render(request, 'quanly/customer_view.html', {})

@quanly_required
def customer_list(request):
    users = User.objects.filter(excluded_users_filter).order_by('-id')
    # users = User.objects.all()
    
    paginator = Paginator(users, 10)  # Show 10 subcategories per page.
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)
    
    # Tạo query string rỗng vì customer_list không có filter
    filtered_query_params = ''

    context = {
        'users':users,
        
        'page_obj': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,
        
        'URL_name':reverse('quanly:customer_list'),
        'target_container_id': '#customer-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/customer_list.html', context)
    return render(request, 'quanly/customer_list.html', context)

@quanly_required
def comment_view(request):
    Comment.objects.filter(is_read=False).update(is_read=True)
    return render(request, 'quanly/comment_view.html', {})

@quanly_required
def comment_list(request):
    Comment.objects.filter(is_read=False).update(is_read=True)
    comments = Comment.objects.all().order_by('-id')
    comments_for_page, table_sort = sort_table(request, comments, {
        'user': Col('user__username'),
        'post': Col('post__title'),
        'content': Col('content'),
        'created_at': Col('created_at', kind='date'),
    })

    paginator = Paginator(comments_for_page, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    filtered_query_params = query_params_without_page(request)

    context = {
        'comments': comments,
        'table_sort': table_sort,

        'page_obj': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,

        'URL_name': reverse('quanly:comment_list'),
        'target_container_id': '#comment-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/comment_list.html', context)
    return render(request, 'quanly/comment_list.html', context)

@quanly_required
def delete_comment(request, id):
    current_comment = get_object_or_404(Comment, id=id)
    
    if request.method == 'POST':
        current_comment.delete()
        return generate_response(f"Đã xóa bình luận {current_comment}.")
    
    return render(request, 'quanly/comment_form.html', {'current_comment':current_comment,})

############# Post #############
@quanly_required
def post_view(request):
    posts = Post.objects.all().order_by('-id')
        
    # Lọc queryset sử dụng query string
    # post_filter = postFilter(request.GET, queryset=posts)
    # form = post_filter.form
    # posts = post_filter.qs
        
    return render(request, 'quanly/post_view.html', {
        # 'form': form,                                                        
        'posts':posts,
        })

@quanly_required
def post_list(request):
    # Lấy ra query string từ request
    query_params = request.GET.copy()
    query_params.pop('page', None)  # Remove the 'page' parameter to avoid duplication

    # Lấy queryset ban đầu
    posts = Post.objects.all()

    # Số lượng sản phẩm trước khi lọc
    total_posts = posts.count()

    # Áp dụng bộ lọc
    post_filter = PostFilter(query_params, queryset=posts)
    form = post_filter.form
    posts = post_filter.qs

    # Số lượng bài viết sau khi lọc
    filtered_posts_count = posts.count()

    # Sắp xếp mặc định: bài viết mới nhất
    posts = posts.order_by('-id')
    posts, table_sort = sort_table(request, posts, {
        'subject': Col('subject__title', 'subsubject__title'),
        'title': Col('title'),
        'published_at': Col('published_at', kind='date'),
    })

    # Phân trang
    paginator = Paginator(posts, 10)  # Hiển thị 10 bài viết mỗi trang
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    # Tạo query string cho các bộ lọc, loại bỏ 'page'
    filtered_query_params = urlencode(query_params)

    context = {
        'form': form,
        'table_sort': table_sort,
        'page_obj': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,
        'filtered_posts_count': filtered_posts_count,
        'total_posts': total_posts,
        'URL_name': reverse('quanly:post_list'),
        'target_container_id': '#post-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/post_list.html', context)
    return render(request, 'quanly/post_list.html', context)


@quanly_required
def add_post(request):
    if request.method == 'POST':
        post_form = PostForm(request.POST, request.FILES)
        photo_form = PostPhotoForm(request.POST, request.FILES)

        if post_form.is_valid() and photo_form.is_valid():
            post = post_form.save(commit=False)
            post.request = request  # Pass the request object to the model instance, để thực hiện hàm user_directory_path_post
            # post.user = request.user
            post.save()

            for f in request.FILES.getlist('photo'):
                photo = PostPhoto(post=post, photo=f)
                photo.request = request  # Pass the request object to each ProductPhoto instance
                photo.save()

            # return HttpResponse('upload multi thành công')
            return generate_response(f"Đã thêm {post.title}.")
        else:
            # Lấy lỗi từ form
            errors = post_form.errors.as_data()
            if 'title' in errors:
                return generate_response('Tiêu đề này đã tồn tại.', type='bg-danger')
            elif '__all__' in errors:
                return generate_response(f'Số lượng Bài Viết không được vượt quá {LIMIT_PRODUCT_OR_POST}.', type='bg-danger')
            return generate_response('Có lỗi xảy ra khi thêm bài viết.', type='bg-danger')

    else:
        post_form = PostForm()
        photo_form = PostPhotoForm()
        return render(request, 'quanly/post_form.html', {'post_form': post_form,
                                                                    'photo_form': photo_form,
                                                                    })

@quanly_required
def delete_post(request, id):
    if request.method == 'POST':
        current_post = get_object_or_404(Post, id=id)
        current_post.delete()
        return generate_response(f"Đã xóa {current_post.title}.")
    
@quanly_required
def edit_post(request, id):
    current_post = Post.objects.get(id=id)

    if request.method == 'POST':
        post_form = PostForm(request.POST, request.FILES, instance=current_post)
        photo_form = PostPhotoForm(request.POST, request.FILES, instance=current_post)
        
        if post_form.is_valid() and photo_form.is_valid():
            post = post_form.save(commit=False)
            post.request = request  # Pass the request object to the model instance, để thực hiện hàm user_directory_path_product
            post.save()

            if request.FILES.get('photo'):
                PostPhoto.objects.filter(post=post).delete() # xóa hết những photos hiện có rồi mới tạo những photos mới
                for f in request.FILES.getlist('photo'):
                    photo = PostPhoto(post=post, photo=f)
                    photo.request = request  # Pass the request object to each ProductPhoto instance
                    photo.save()

            return generate_response(f"Cập nhật {post.title}.")
        else:
            # Lấy lỗi từ form
            errors = post_form.errors.as_data()
            if 'title' in errors:
                return generate_response('Tiêu đề này đã tồn tại.', type='bg-danger')
            elif '__all__' in errors:
                return generate_response(f'Số lượng Bài Viết không được vượt quá {LIMIT_PRODUCT_OR_POST}.', type='bg-danger')
            return generate_response('Có lỗi xảy ra khi cập nhật bài viết.', type='bg-danger')
    
    else:
        post_form = PostForm(instance=current_post)
        photo_form = PostPhotoForm(instance=current_post)
        return render(request, 'quanly/post_form.html', {'current_post':current_post,
                                                                    'post_form':post_form,
                                                                    'photo_form': photo_form,
                                                                    })

@quanly_required
def edit_content(request, id):
    current_post = get_object_or_404(Post, id=id)
    current_content = get_object_or_404(PostContent, post=current_post)

    if request.method == 'POST':
        form = ContentForm(request.POST, request.FILES, instance=current_content)

        if form.is_valid():
            form.save()
            messages.success(request, (f"Cập nhật {current_post.title}."))
            return redirect('quanly:post_view')

    else:
        form = ContentForm(instance=current_content)
    
    return render(request, 'quanly/content_form.html', {'current_post':current_post,
                                                                'current_content': current_content,
                                                                'form': form,})


############# Subject #############
@quanly_required
def subject_view(request):
    # Annotate subjects with the count of posts
    subjects = Subject.objects.annotate(post_count=Count('posts'))

    # Prepare the data for the chart
    chart_data = [{'value': subject.post_count, 'name': subject.title} for subject in subjects]    

    return render(request, 'quanly/subject_view.html', {'chart_data': json.dumps(chart_data),})

@quanly_required
def subject_list(request):
    subjects = Subject.objects.annotate(post_count=Count('posts')).order_by('title')
    subjects, table_sort = sort_table(request, subjects, {
        'title': Col('title'),
        'post_count': Col('post_count', kind='number'),
    })

    paginator = Paginator(subjects, 10)  # Show 10 subjects per page.
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    filtered_query_params = query_params_without_page(request)

    context = {
        'table_sort': table_sort,
        'page_obj_subject': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,

        'URL_name': reverse('quanly:subject_list'),
        'target_container_id': '#subject-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/subject_list.html', context)
    return render(request, 'quanly/subject_list.html', context)

@quanly_required
def add_subject(request):
    if request.method == 'POST':
        form = SubjectForm(request.POST, request.FILES)

        if form.is_valid():
            subject = form.save(commit=False)
            subject.request = request  # Pass the request object to the model instance, để thực hiện hàm user_directory_path_subject
            subject.save()
            return generate_response(f"Đã thêm {subject.title}.")
    else:
        form = SubjectForm()
        
    return render(request, 'quanly/subject_form.html', {'form': form,})

@quanly_required
def delete_subject(request, id):
    if request.method == 'POST':
        current_subject = get_object_or_404(Subject, id=id)
        current_subject.delete()
        return generate_response(f"Đã xóa {current_subject.title}.")

@quanly_required
def edit_subject(request, id):
    current_subject = get_object_or_404(Subject, id=id)

    if request.method == 'POST':
        form = SubjectForm(request.POST, request.FILES, instance=current_subject)

        if form.is_valid():
            subject = form.save(commit=False)
            subject.request = request  # Pass the request object to the model instance, để thực hiện hàm user_directory_path_subject
            subject.save()
            return generate_response(f"Cập nhật {current_subject.title}.")

    else:
        form = SubjectForm(instance=current_subject)
    
    return render(request, 'quanly/subject_form.html', {'current_subject': current_subject,
                                                                'form': form,})


############# SubSubject #############
@quanly_required
def subsubject_view(request):
    return redirect('quanly:subject_view')

@quanly_required
def subsubject_list(request):
    subsubjects = SubSubject.objects.all().order_by('subject__title', 'title')
    subsubjects, table_sort = sort_table(request, subsubjects, {
        'subject': Col('subject__title', 'title'),
        'title': Col('title'),
    })

    paginator = Paginator(subsubjects, 10)  # Show 10 subsubjects per page.
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    filtered_query_params = query_params_without_page(request)

    context = {
        'table_sort': table_sort,
        'page_obj_subsubject': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,

        'URL_name': reverse('quanly:subsubject_list'),
        'target_container_id': '#subsubject-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/subsubject_list.html', context)
    return render(request, 'quanly/subsubject_list.html', context)


@quanly_required
def add_subsubject(request):
    if request.method == 'POST':
        subsubject_form = SubSubjectForm(request.POST, request.FILES)

        if subsubject_form.is_valid():
            subsubject = subsubject_form.save(commit=False)
            # subsubject.user = request.user
            subsubject.request = request
            subsubject.save()
            return generate_response(f"Đã thêm {subsubject.title}.")

    else:
        subsubject_form = SubSubjectForm()
        return render(request, 'quanly/subsubject_form.html', {'subsubject_form': subsubject_form,})

@quanly_required
def delete_subsubject(request, id):
    if request.method == 'POST':
        current_subsubject = SubSubject.objects.get(id=id)
        current_subsubject.delete()
        return generate_response(f"Đã xóa {current_subsubject.title}.")

@quanly_required
def edit_subsubject(request, id):
    current_subsubject = SubSubject.objects.get(id=id)

    if request.method == 'POST':
        subsubject_form = SubSubjectForm(request.POST, request.FILES, instance=current_subsubject)
        if subsubject_form.is_valid():
            subsubject = subsubject_form.save(commit=False)
            subsubject.request = request
            subsubject.save()
            return generate_response(f"Cập nhật {subsubject.title}.")
    
    else:
        subsubject_form = SubSubjectForm(instance=current_subsubject)
        return render(request, 'quanly/subsubject_form.html', {'current_subsubject':current_subsubject,
                                                                                    'subsubject_form':subsubject_form,})

@quanly_required
def get_subsubjects(request):
    subject_id = request.GET.get('subject_id')
    subsubjects = SubSubject.objects.filter(subject_id=subject_id).order_by('title')
    return JsonResponse(list(subsubjects.values('id', 'title')), safe=False)

############# Contact #############
@quanly_required
def contact_badge(request):
    """Trả về đúng 1 <li> badge liên hệ mới — dùng cho HTMX polling ở header (mỗi 30s), xem quanly/partials/contact_badge.html."""
    unread_contacts_count = Contact.objects.filter(is_read=False).count()
    return render(request, 'quanly/partials/contact_badge.html', {'unread_contacts_count': unread_contacts_count})

@quanly_required
def contact_view(request):
    Contact.objects.filter(is_read=False).update(is_read=True)

    return render(request, 'quanly/contact_view.html', {})

@quanly_required
def contact_list(request):
    contacts = Contact.objects.all().order_by('-id')
    contacts, table_sort = sort_table(request, contacts, {
        'name': Col('name'),
        'phone': Col('phone'),
        'email': Col('email'),
        'message': Col('message'),
        'created_at': Col('created_at', kind='date'),
    })

    paginator = Paginator(contacts, 10)  # Show 10 contacts per page.
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    filtered_query_params = query_params_without_page(request)

    context = {
        'table_sort': table_sort,
        'page_obj_contact': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,

        'URL_name': reverse('quanly:contact_list'),
        'target_container_id': '#contact-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/contact_list.html', context)
    return render(request, 'quanly/contact_list.html', context)

@quanly_required
def delete_contact(request, id):
    current_contact = get_object_or_404(Contact, id=id)

    if request.method == 'POST':
        current_contact.delete()
        return generate_response(f"Đã xóa liên hệ {current_contact.name}.")

    return render(request, 'quanly/contact_form.html', {'current_contact': current_contact})

@quanly_required
def bulk_delete_contacts(request):
    if request.method == 'POST':
        contact_ids = request.POST.getlist('contact_ids')
        if not contact_ids:
            ids_str = request.POST.get('ids', '')
            if ids_str:
                contact_ids = [i.strip() for i in ids_str.split(',') if i.strip().isdigit()]

        if contact_ids:
            deleted_count, _ = Contact.objects.filter(id__in=contact_ids).delete()
            return generate_response(f"Đã xóa thành công {deleted_count} liên hệ.")
        return generate_response("Không có liên hệ nào được chọn để xóa.", type="bg-warning")

    contact_ids = request.GET.getlist('contact_ids')
    if not contact_ids:
        ids_str = request.GET.get('ids', '')
        if ids_str:
            contact_ids = [i.strip() for i in ids_str.split(',') if i.strip().isdigit()]

    contacts = Contact.objects.filter(id__in=contact_ids).order_by('-id')
    return render(request, 'quanly/contact_bulk_delete_modal.html', {
        'contacts': contacts,
        'count': contacts.count(),
    })


############# email #############
@quanly_required
def email_view(request):
    return render(request, 'quanly/email_view.html', {})

@quanly_required
def email_list(request):
    users = User.objects.filter(excluded_users_filter).order_by('-id')
    contacts = Contact.objects.all().order_by('-id')
    
    # Tạo danh sách users_contacts gồm cả users và contacts, lấy các cột name, phone, email (nếu không có thì để trống)
    users_contacts = []

    # Thêm từ users
    for user in users:
        # Lấy fullname nếu có, nếu fullname rỗng thì lấy username
        if hasattr(user, 'profile'):
            fullname = getattr(user.profile, 'fullname', '')
            name = fullname if fullname else getattr(user, 'username', '')
            phone = getattr(user.profile, 'phone', '')
            birthday = getattr(user.profile, 'birthday', '')
            gender = getattr(user.profile, 'gender', '')
        else:
            name = getattr(user, 'username', '')
            phone = ''
            birthday = ''
            gender = ''
        users_contacts.append({
            'name': name,
            'phone': phone,
            'email': getattr(user, 'email', ''),
            'birth_date': birthday,
            'gender': gender,
        })
    # print(f"users: {users}")

    # Thêm từ contacts
    for contact in contacts:
        users_contacts.append({
            'name': getattr(contact, 'name', ''),
            'phone': getattr(contact, 'phone', ''),
            'email': getattr(contact, 'email', ''),
        })
    # print(f"contacts: {contacts}")

    emails, table_sort = sort_table(request, users_contacts, {
        'name': Col('name'),
        'phone': Col('phone'),
        'email': Col('email'),
        'birth_date': Col('birth_date', kind='date'),
        'gender': Col('gender'),
    })

    paginator = Paginator(emails, 10)  # Show 10 emails per page.
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)

    filtered_query_params = query_params_without_page(request)

    context = {
        'table_sort': table_sort,
        'page_obj_email': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': filtered_query_params,

        'URL_name': reverse('quanly:email_list'),
        'target_container_id': '#email-list-container',
    }

    if request.headers.get('HX-Request'):
        return render(request, 'quanly/email_list.html', context)
    return render(request, 'quanly/email_list.html', context)

def _marketing_recipients(values):
    seen = set()
    emails = []
    for raw in values:
        for part in str(raw).replace(';', ',').split(','):
            email = part.strip()
            if not email:
                continue
            try:
                validate_email(email)
            except ValidationError:
                continue
            key = email.lower()
            if key in seen:
                continue
            seen.add(key)
            emails.append(email)
    return emails


@quanly_required
def send_marketing_email(request):
    if request.method == "POST":
        subject = request.POST.get("subject", "Bản tin từ eApp Blog")
        message = request.POST.get("message", "")
        recipient_list = _marketing_recipients(request.POST.getlist('recipients'))

        if not recipient_list or not message:
            return JsonResponse({"error": "Vui lòng nhập đầy đủ thông tin."}, status=400)

        for email in recipient_list:
            send_templated_mail(
                template_name='marketing_email',  # Không cần .html ở đây
                from_email=None,
                recipient_list=[email],
                context={
                    'site_name': 'eApp Blog',
                    'subject': subject,
                    # 'name': '',
                    # 'phone': '',
                    'email': email,
                    'message': message,
                    'date_today': timezone.now().strftime('%d-%m-%Y'),
                },
            )
        return generate_response(f"Đã gửi email quảng cáo thành công.")

    selected = _marketing_recipients(request.GET.getlist('recipients'))
    return render(request, 'quanly/marketing_email_form.html', {
        'recipients': ', '.join(selected),
    })

############# View #############
ACCESS_MODE_NORMAL = 'binh-thuong'
ACCESS_MODE_SUSPICIOUS = 'bat-thuong'
ACCESS_MODE_BLOCKED = 'da-chan'
ACCESS_MODES = {ACCESS_MODE_NORMAL, ACCESS_MODE_SUSPICIOUS, ACCESS_MODE_BLOCKED}


def _access_mode(request):
    mode = request.POST.get('che_do') or request.GET.get('che_do') or ACCESS_MODE_NORMAL
    if mode not in ACCESS_MODES:
        return ACCESS_MODE_NORMAL
    return mode


def _access_page(request):
    return request.POST.get('page') or request.GET.get('page') or 1


def _ip_refusal(request, ip):
    """Lý do không được chặn IP này, hoặc None."""
    if not ip:
        return 'IP không hợp lệ.'
    if ip == client_ip(request) or is_loopback_ip(ip):
        return 'Không chặn IP đang dùng để quản lý.'
    if is_protected_ip(ip):
        return 'Không chặn IP máy chủ.'
    return None


def _duration_vi(start, end):
    """'3 ngày 4 giờ', '2 giờ 15 phút', '12 phút', 'dưới 1 phút'."""
    if not start or not end or end <= start:
        return ''
    minutes = int((end - start).total_seconds() // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f'{days} ngày {hours} giờ' if hours else f'{days} ngày'
    if hours:
        return f'{hours} giờ {minutes} phút' if minutes else f'{hours} giờ'
    return f'{minutes} phút' if minutes else 'dưới 1 phút'


def _modal_done(message, message_type='bg-success'):
    """Phản hồi rỗng cho modal: đóng modal, làm mới danh sách, hiện toast thông báo."""
    response = HttpResponse(status=204)
    response['HX-Trigger'] = json.dumps({
        'showMessage': {'message': message, 'type': message_type},
        'listChange': None,
    })
    return response


def _render_access_list(request, message=None, message_type='bg-success'):
    che_do = _access_mode(request)
    current_ip = client_ip(request)
    mark_admin_ip(current_ip)
    if che_do == ACCESS_MODE_SUSPICIOUS:
        SuspiciousAccess.objects.filter(is_read=False).update(is_read=True)
    BlockedIP.objects.filter(expires_at__lt=timezone.now()).delete()
    suspicious_count = SuspiciousAccess.objects.filter(is_read=False).count()
    blocked_ips = set(BlockedIP.objects.values_list('ip_address', flat=True))
    protected_ips = {'127.0.0.1', '::1'}
    if current_ip:
        protected_ips.add(current_ip)

    if che_do == ACCESS_MODE_SUSPICIOUS:
        rows = SuspiciousAccess.objects.all()
        columns = {
            'created_at': Col('created_at', kind='date'),
            'ip_address': Col('ip_address'),
            'method': Col('method'),
            'path': Col('path'),
            'reason': Col('reason', kind='choice'),
        }
    elif che_do == ACCESS_MODE_BLOCKED:
        rows = BlockedIP.objects.all()
        columns = {
            'ip_address': Col('ip_address'),
            'source': Col('source', kind='choice'),
            'note': Col('note'),
            'created_at': Col('created_at', kind='date'),
            'expires_at': Col('expires_at', kind='date'),
        }
    else:
        rows = PageView.objects.all().order_by('-view_count')
        columns = {
            'path': Col('path'),
            'view_count': Col('view_count', kind='number', desc_first=True),
        }
    rows, table_sort = sort_table(request, rows, columns)

    paginator = Paginator(rows, 10)
    page_obj = paginator.get_page(_access_page(request))
    elided_page_range = paginator.get_elided_page_range(number=page_obj.number, on_each_side=2, on_ends=1)
    protected_ips |= {
        row.ip_address for row in page_obj
        if getattr(row, 'ip_address', None) and is_protected_ip(row.ip_address)
    }
    threshold, window_minutes, days = auto_block_settings()

    response = render(request, 'quanly/view_list.html', {
        'che_do': che_do,
        'suspicious_count': suspicious_count,
        'blocked_count': len(blocked_ips),
        'blocked_ips': blocked_ips,
        'protected_ips': protected_ips,
        'current_ip': current_ip,
        'auto_block_rule': f'{threshold} lượt bất thường / {window_minutes} phút → chặn {days} ngày',
        'table_sort': table_sort,
        'page_obj_view': page_obj,
        'page_obj': page_obj,
        'elided_page_range': elided_page_range,
        'filtered_query_params': urlencode({'che_do': che_do, **({'sort': request.GET['sort']} if table_sort['key'] else {})}),
        'URL_name': reverse('quanly:view_list'),
        'target_container_id': '#view-list-container',
    })
    if message:
        response['HX-Trigger'] = json.dumps({
            'showMessage': {'message': message, 'type': message_type},
        })
    return response


@quanly_required
def view_view(request):
    mark_admin_ip(client_ip(request))
    return render(request, 'quanly/view_view.html', {
        'che_do': _access_mode(request),
    })


@quanly_required
def view_list(request):
    return _render_access_list(request)


@quanly_required
@require_GET
def ip_detail(request):
    """Modal thống kê một IP: số lượt bình thường / bất thường, khoảng thời gian, các request bất thường gần nhất."""
    ip = normalize_ip(request.GET.get('ip'))
    if not ip:
        return HttpResponse('IP không hợp lệ.', status=400)
    now = timezone.now()
    stat = IPStat.objects.filter(ip_address=ip).first()
    suspicious = SuspiciousAccess.objects.filter(ip_address=ip)
    first_suspicious = suspicious.order_by('created_at').values_list('created_at', flat=True).first()
    last_suspicious = suspicious.order_by('-created_at').values_list('created_at', flat=True).first()
    seen = [t for t in (stat and stat.first_seen, stat and stat.last_seen, first_suspicious, last_suspicious) if t]
    first_seen, last_seen = (min(seen), max(seen)) if seen else (None, None)
    by_reason = {row['reason']: row['total'] for row in suspicious.values('reason').annotate(total=Count('id'))}
    return render(request, 'quanly/ip_detail.html', {
        'ip': ip,
        'stat': stat,
        'normal_count': stat.normal_count if stat else 0,
        'suspicious_count': suspicious.count(),
        'suspicious_24h': suspicious.filter(created_at__gte=now - _timedelta(hours=24)).count(),
        'suspicious_7d': suspicious.filter(created_at__gte=now - _timedelta(days=7)).count(),
        'reasons': [(label, by_reason.get(code, 0)) for code, label in SuspiciousAccess.REASON_CHOICES],
        'first_seen': first_seen,
        'last_seen': last_seen,
        'span': _duration_vi(first_seen, last_seen),
        'recent_suspicious': suspicious[:15],
        'blocked': BlockedIP.active().filter(ip_address=ip).first(),
        'refusal': _ip_refusal(request, ip),
        'che_do': _access_mode(request),
        'page': _access_page(request),
    })


def _block_ip_modal(request, ip='', error=''):
    return render(request, 'quanly/block_ip_form.html', {
        'che_do': _access_mode(request),
        'page': _access_page(request),
        'ip': ip,
        'error': error,
    })


@quanly_required
@require_GET
def block_ip_form(request):
    """Modal Chặn IP: trống (nút Chặn IP) hoặc điền sẵn IP (nút Chặn trên dòng / trong modal thống kê)."""
    return _block_ip_modal(request, normalize_ip(request.GET.get('ip')) or '')


@quanly_required
@require_POST
def block_ip(request):
    raw_ip = (request.POST.get('ip') or '').strip()
    ip = normalize_ip(raw_ip)
    from_modal = request.POST.get('modal') == '1'
    error = _ip_refusal(request, ip)
    if error:
        if from_modal:
            return _block_ip_modal(request, raw_ip, error)
        return _render_access_list(request, error, 'bg-danger')

    latest = SuspiciousAccess.objects.filter(ip_address=ip).first()
    note = ''
    if latest:
        note = f'{latest.get_reason_display()} · {latest.path}'[:255]
    BlockedIP.objects.update_or_create(ip_address=ip, defaults={
        'note': note, 'source': BlockedIP.SOURCE_MANUAL, 'expires_at': None,
    })
    if from_modal:
        return _modal_done(f'Đã chặn {ip}.')
    return _render_access_list(request, f'Đã chặn {ip}.')


@quanly_required
@require_GET
def unblock_ip_form(request):
    ip = normalize_ip(request.GET.get('ip'))
    return render(request, 'quanly/unblock_ip_form.html', {
        'ip': ip,
        'blocked': BlockedIP.objects.filter(ip_address=ip).first() if ip else None,
        'che_do': _access_mode(request),
        'page': _access_page(request),
    })


@quanly_required
@require_POST
def unblock_ip(request):
    ip = normalize_ip(request.POST.get('ip'))
    from_modal = request.POST.get('modal') == '1'
    if not ip:
        message, message_type = 'IP không hợp lệ.', 'bg-danger'
    else:
        deleted, _ = BlockedIP.objects.filter(ip_address=ip).delete()
        message, message_type = (f'Đã bỏ chặn {ip}.', 'bg-success') if deleted else ('IP này chưa bị chặn.', 'bg-danger')
    if from_modal:
        return _modal_done(message, message_type)
    return _render_access_list(request, message, message_type)
