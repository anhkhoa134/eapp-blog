from django.db import migrations, models
from django.db.models import F


def publish_existing_posts(apps, schema_editor):
    """Mọi bài đã có trước khi thêm trạng thái đều coi là đã xuất bản."""
    Post = apps.get_model('App_Post', 'Post')
    Post.objects.update(status='published')
    # Bài cũ thiếu ngày hiển thị -> lấy ngày tạo làm ngày đăng
    Post.objects.filter(published_at__isnull=True).update(published_at=F('created_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('App_Post', '0002_alter_post_slug_alter_subject_slug_and_more'),
    ]

    operations = [
        # Đổi tên giữ nguyên dữ liệu (display_at -> published_at)
        migrations.RenameField(
            model_name='post',
            old_name='display_at',
            new_name='published_at',
        ),
        migrations.AlterField(
            model_name='post',
            name='published_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='post',
            name='status',
            field=models.CharField(choices=[('draft', 'Nháp'), ('published', 'Xuất bản')], db_index=True, default='draft', max_length=20),
        ),
        migrations.RunPython(publish_existing_posts, migrations.RunPython.noop),
        # Quyền xuất bản tách riêng (agent mặc định chỉ tạo nháp)
        migrations.AlterModelOptions(
            name='post',
            options={'ordering': ('-id',), 'permissions': [('publish_post', 'Có thể xuất bản bài viết')], 'verbose_name_plural': 'Post'},
        ),
        # Mã do agent tự đặt để gửi lại không tạo bài trùng
        migrations.AddField(
            model_name='post',
            name='external_id',
            field=models.CharField(blank=True, max_length=100, null=True, unique=True),
        ),
    ]
