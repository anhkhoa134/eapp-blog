import json
import logging
import os
import random
from datetime import timedelta
from ipaddress import ip_address as _parse_ip

from django.conf import settings
from django.db import IntegrityError
from django.db.models import F
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound, JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from App_Core.constants import MAX_UPLOAD_REQUEST_SIZE, MAX_UPLOAD_SIZE

logger = logging.getLogger('App_Core')

def generate_response(message, type='bg-success'):
    # print(message, type)
    return HttpResponse(
        status=204,
        headers={
            'HX-Trigger': json.dumps({
                "listChange": None,
                "showMessage": {"message": message, "type": type}
            })
        }
    )

# Tính tổng dung lượng thư mục
def get_directory_size(directory):
    total_size = 0
    for dirpath, dirnames, filenames in os.walk(directory):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if os.path.exists(fp):
                total_size += os.path.getsize(fp)
    return total_size

# Cấu hình Middleware chạy khi User thực hiện Upload (điều kiện yêu cầu User phải đăng nhập)
# Nếu một lần upload hoặc tổng dung lượng toàn Project vượt giới hạn thì không được Upload
class UploadLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # API (/api/): user của token chỉ có sau khi DRF xác thực, nên kiểm tra mọi request có file
        is_api = request.path.startswith('/api/')
        if request.method in ('POST', 'PUT', 'PATCH') and (is_api or request.user.is_authenticated) and request.FILES:
            total_size = get_directory_size(settings.BASE_DIR)
            file_size = sum(
                file.size
                for _, files in request.FILES.lists()
                for file in files
            )

            if file_size > MAX_UPLOAD_REQUEST_SIZE:
                message = f"Mỗi lần upload không được vượt quá {MAX_UPLOAD_REQUEST_SIZE // (1024 * 1024)}MB."
                if is_api:
                    return JsonResponse({'detail': message}, status=413)
                return generate_response(message, type='bg-danger')

            if total_size + file_size > MAX_UPLOAD_SIZE:
                # html_content = render_to_string('partials/upload_limit_exceeded.html')
                # return HttpResponse(html_content)
                # return HttpResponseForbidden('You have exceeded your upload limit.')
                message = "Vượt quá tổng dung lượng Project cho phép."
                if is_api:
                    return JsonResponse({'detail': message}, status=413)
                return generate_response(message, type='bg-danger')

        response = self.get_response(request)
        return response

def _strip_port(raw_ip):
    raw_ip = (raw_ip or '').strip()
    if raw_ip.count(':') == 1 and '.' in raw_ip:  # '1.2.3.4:5678'
        raw_ip = raw_ip.rsplit(':', 1)[0]
    return raw_ip


def normalize_ip(value):
    try:
        return str(_parse_ip((value or '').strip()))
    except ValueError:
        return None


def client_ip(request):
    """IP thật của khách: X-Real-IP, rồi phần tử CUỐI của X-Forwarded-For, rồi REMOTE_ADDR."""
    real_ip = normalize_ip(_strip_port(request.META.get('HTTP_X_REAL_IP')))
    if real_ip:
        return real_ip
    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded_for:
        last = normalize_ip(_strip_port(forwarded_for.split(',')[-1]))
        if last:
            return last
    return normalize_ip(_strip_port(request.META.get('REMOTE_ADDR')))


def is_loopback_ip(value):
    normalized = normalize_ip(value)
    if not normalized:
        return False
    return _parse_ip(normalized).is_loopback


def is_ip_blocked(value):
    """IP đang bị chặn (bỏ qua lệnh chặn tự động đã hết hạn)."""
    if not value:
        return False
    from App_Core.models import BlockedIP
    return BlockedIP.active().filter(ip_address=value).exists()


PROTECTED_IPS = frozenset({'127.0.0.1', '::1', '103.116.39.131', '103.245.237.105'})


def is_protected_ip(value):
    normalized = normalize_ip(value)
    return bool(normalized) and (normalized in PROTECTED_IPS or _parse_ip(normalized).is_loopback)


def auto_block_settings():
    return (
        getattr(settings, 'ACCESS_AUTO_BLOCK_THRESHOLD', 5),
        getattr(settings, 'ACCESS_AUTO_BLOCK_WINDOW_MINUTES', 10),
        getattr(settings, 'ACCESS_AUTO_BLOCK_DAYS', 7),
    )


def maybe_auto_block(ip):
    """Chặn tự động nếu đủ ngưỡng. Không chặn IP được bảo vệ, IP quản trị (IPStat.is_admin), IP đang bị chặn."""
    from App_Core.models import BlockedIP, IPStat, SuspiciousAccess

    if not ip or is_protected_ip(ip) or is_ip_blocked(ip):
        return None
    if IPStat.objects.filter(ip_address=ip, is_admin=True).exists():
        return None
    threshold, window_minutes, days = auto_block_settings()
    since = timezone.now() - timedelta(minutes=window_minutes)
    count = SuspiciousAccess.objects.filter(ip_address=ip, created_at__gte=since).count()
    if count < threshold:
        return None
    blocked, _ = BlockedIP.objects.update_or_create(ip_address=ip, defaults={
        'source': BlockedIP.SOURCE_AUTO,
        'expires_at': timezone.now() + timedelta(days=days),
        'note': f'Tự động: {count} lượt bất thường trong {window_minutes} phút',
    })
    logger.warning('Auto-blocked %s for %s days (%s suspicious requests in %s min)', ip, days, count, window_minutes)
    return blocked


ACCESS_KEEP_DAYS = 90


def touch_ip_stat(ip, *, suspicious, path='', user_agent=''):
    """Cộng 1 lượt (bình thường hoặc bất thường) cho IP, cập nhật lần cuối thấy."""
    from App_Core.models import IPStat

    if not ip:
        return
    now = timezone.now()
    counter = 'suspicious_count' if suspicious else 'normal_count'
    values = {
        counter: F(counter) + 1,
        'last_seen': now,
        'last_path': (path or '')[:255],
        'last_user_agent': (user_agent or '')[:500],
    }
    if IPStat.objects.filter(ip_address=ip).update(**values):
        return
    try:
        IPStat.objects.create(
            ip_address=ip,
            first_seen=now,
            last_seen=now,
            last_path=values['last_path'],
            last_user_agent=values['last_user_agent'],
            **{counter: 1},
        )
    except IntegrityError:
        IPStat.objects.filter(ip_address=ip).update(**values)


def mark_admin_ip(ip):
    """IP đang mở trang quản lý Truy cập: đánh dấu để không bao giờ bị chặn tự động."""
    from App_Core.models import IPStat

    if not ip:
        return
    now = timezone.now()
    if not IPStat.objects.filter(ip_address=ip).update(is_admin=True, last_seen=now):
        try:
            IPStat.objects.create(ip_address=ip, first_seen=now, last_seen=now, is_admin=True)
        except IntegrityError:
            IPStat.objects.filter(ip_address=ip).update(is_admin=True)


def prune_access_records():
    from App_Core.models import BlockedIP, IPStat, SuspiciousAccess

    cutoff = timezone.now() - timedelta(days=ACCESS_KEEP_DAYS)
    SuspiciousAccess.objects.filter(created_at__lt=cutoff).delete()
    IPStat.objects.filter(last_seen__lt=cutoff, is_admin=False).delete()
    BlockedIP.objects.filter(expires_at__lt=timezone.now()).delete()


def record_suspicious_access(request, reason):
    """Ghi một lượt truy cập bất thường rồi xét chặn tự động. Lỗi DB không đổi phản hồi chặn."""
    from App_Core.models import SuspiciousAccess

    try:
        ip = client_ip(request)
        path = request.get_full_path() or ''
        user_agent = request.META.get('HTTP_USER_AGENT') or ''
        SuspiciousAccess.objects.create(
            path=path[:255],
            method=(request.method or '')[:10],
            ip_address=ip,
            user_agent=user_agent[:2000],
            reason=reason,
        )
        touch_ip_stat(ip, suspicious=True, path=path, user_agent=user_agent)
        maybe_auto_block(ip)
        if random.random() < 0.01:
            prune_access_records()
    except Exception:
        logger.exception('Could not store suspicious access')


# Cấu hình Middleware để đếm số lần truy cập vào các trang
# và lưu vào model PageView
def PageViewMiddleware(get_response):
    def middleware(request):
        # Import PageView khi cần thiết để tránh vòng lặp
        from App_Core.models import PageView

        path = request.path
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        ip_address = client_ip(request)

        # Danh sách các đường dẫn đáng ngờ cần theo dõi
        suspicious_patterns = [
            # PHP và web files
            '.php', '.env', 'config.php', 'wp-', 'admin', 'api', 
            'swagger', 'openapi', 'docker', 'backup', 'log',
            'database', 'credentials', 'aws', 'ssh', 'git',
            
            # Git và IDE files
            '.gitignore', '.cursorignore', '.vscode', '.idea', '.vs',
            '.gitattributes', '.gitmodules', '.gitkeep',
            '.editorconfig', '.prettierrc', '.eslintrc',
            
            # SQL files và database
            '.sql', '.db', '.sqlite', '.sqlite3', '.mdb', '.accdb',
            'database.sql', 'schema.sql', 'migration.sql',
            'backup.sql', 'dump.sql', 'export.sql',
            'db_backup', 'db_dump', 'database_backup',
            
            # File extensions đáng ngờ (không phải static files)
            '.doc', '.docx', '.md', '.markdown', '.rtf',
            '.pdf', '.xls', '.xlsx', '.ppt', '.pptx', '.odt',
            '.zip', '.rar', '.7z', '.tar', '.gz', '.bz2',
            '.exe', '.bat', '.cmd', '.sh', '.ps1', '.vbs',
            '.ini', '.cfg', '.conf', '.config', '.properties',
            '.log', '.tmp', '.temp', '.bak', '.old', '.orig',
            '.key', '.pem', '.crt', '.cer', '.p12', '.pfx',
            '.py', '.pl', '.rb', '.go', '.java', '.cpp', '.c',
            '.asp', '.aspx', '.jsp', '.cfm', '.cgi', '.fcgi'
        ]
        
        # Loại trừ các file hợp lệ
        allowed_files = [
            'robots.txt', 'llms.txt', 'sitemap.xml', 'favicon.ico',
            '.well-known/appspecific/com.chrome.devtools.json',
            'admin-guide'
        ]
        
        # REST API cho agent (/api/v1/): không coi là dò quét, không đếm lượt xem.
        # Trang quản lý Agent / API (/quan-ly/agent-api/) chứa chữ 'api' nhưng không phải dò quét.
        is_api = path.startswith('/api/')

        # Kiểm tra nếu là file được phép
        if is_api or path.startswith('/quan-ly/agent-api/') or any(allowed in path for allowed in allowed_files):
            # Không coi là đáng ngờ
            pass
        else:
            # Kiểm tra nếu có pattern đáng ngờ
            is_suspicious = any(pattern in path.lower() for pattern in suspicious_patterns)
            
            if is_suspicious:
                # Log các truy cập đáng ngờ
                logger.warning(f"Suspicious access attempt: {path} from IP: {ip_address}, User-Agent: {user_agent}")
        
        # Chỉ đếm các đường dẫn hợp lệ
        if not path.startswith('/admin/') and not path.startswith('/static/') and not path.startswith('/media/') and not path.startswith('/quan-ly/') and not path.startswith('/quanly/') and not path.startswith('/htmx/') and not is_api:
            page_view, created = PageView.objects.get_or_create(path=path)
            page_view.view_count += 1
            page_view.save()
            try:
                touch_ip_stat(ip_address, suspicious=False, path=path, user_agent=user_agent)
            except Exception:
                logger.exception('Could not update IPStat')

        response = get_response(request)
        return response

    return middleware


# Công cụ tấn công / vulnerability scanner — denylist hẹp theo substring UA.
# Không gồm bot/crawler/curl/wget/python-requests (cần cho SEO và agent tự động).
ATTACK_USER_AGENT_SUBSTRINGS = (
    'sqlmap',
    'nikto',
    'nmap',
    'masscan',
    'zaproxy',
    'owasp zap',
    'burpsuite',
    'burp suite',
    'dirbuster',
    'gobuster',
    'wfuzz',
    'nuclei',
    'acunetix',
    'nessus',
    'openvas',
    'havij',
)


def _is_attack_user_agent(user_agent: str) -> bool:
    ua = (user_agent or '').lower()
    if not ua:
        return False
    return any(token in ua for token in ATTACK_USER_AGENT_SUBSTRINGS)


# Middleware bảo mật để chặn các truy cập đáng ngờ
class SecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path.lower()
        user_agent = request.META.get('HTTP_USER_AGENT', '').lower()

        banned_ip = client_ip(request)
        if is_ip_blocked(banned_ip):
            logger.warning("Blocked banned IP: %s path=%s", banned_ip, request.path)
            return HttpResponseForbidden()
        
        # Danh sách các pattern đáng ngờ cần chặn
        blocked_patterns = [
            # PHP và web files
            '.php', '.env', 'config.php', 'wp-config', 'wp-admin', 
            'admin.php', 'phpmyadmin', 'pma', 'mysql', 'database',
            'backup', 'backup.sql', 'dump.sql', 'error.log', 'access.log',
            'docker-compose', '.git', '.svn', '.htaccess', 'php.ini',
            'swagger', 'openapi', 'api-docs', 'swagger-ui',
            'server-status', 'server-info', 'info.php', 'phpinfo',
            'aws', 'credentials', 'secrets', 'config.json', 'config.yml',
            'ssh', 'id_rsa', 'id_ed25519', 'known_hosts',
            
            # Git và IDE files
            '.gitignore', '.cursorignore', '.vscode', '.idea', '.vs',
            '.gitattributes', '.gitmodules', '.gitkeep',
            '.editorconfig', '.prettierrc', '.eslintrc',
            
            # SQL files và database
            '.sql', '.db', '.sqlite', '.sqlite3', '.mdb', '.accdb',
            'database.sql', 'schema.sql', 'migration.sql',
            'backup.sql', 'dump.sql', 'export.sql',
            'db_backup', 'db_dump', 'database_backup',
            
            # File extensions đáng ngờ (không phải static files)
            '.doc', '.docx', '.md', '.markdown', '.rtf',
            '.pdf', '.xls', '.xlsx', '.ppt', '.pptx', '.odt',
            '.zip', '.rar', '.7z', '.tar', '.gz', '.bz2',
            '.exe', '.bat', '.cmd', '.sh', '.ps1', '.vbs',
            '.ini', '.cfg', '.conf', '.config', '.properties',
            '.log', '.tmp', '.temp', '.bak', '.old', '.orig',
            '.key', '.pem', '.crt', '.cer', '.p12', '.pfx',
            '.py', '.pl', '.rb', '.go', '.java', '.cpp', '.c',
            '.asp', '.aspx', '.jsp', '.cfm', '.cgi', '.fcgi'
        ]
        
        # Loại trừ các file hợp lệ
        allowed_files = [
            'robots.txt', 'llms.txt', 'sitemap.xml', 'favicon.ico',
            '.well-known/appspecific/com.chrome.devtools.json',
            'admin-guide',
            'static/quanly/products.zip',  # File mẫu ZIP cho import sản phẩm
        ]
        
        # Kiểm tra nếu là file được phép
        if any(allowed in path for allowed in allowed_files):
            response = self.get_response(request)
            return response
        
        # Kiểm tra nếu đường dẫn chứa pattern đáng ngờ
        if any(pattern in path for pattern in blocked_patterns):
            from App_Core.models import SuspiciousAccess

            logger.warning("Blocked suspicious request: %s from IP: %s", request.path, client_ip(request))
            record_suspicious_access(request, SuspiciousAccess.REASON_PATH)
            return HttpResponseNotFound()
        
        # Chỉ chặn công cụ tấn công / scanner.
        # Không chặn SEO crawler (Googlebot, bingbot...), AI crawler, curl/wget/python-requests
        # vì substring "bot"/"crawler" từng 403 cả bot tìm kiếm và làm hại SEO.
        if _is_attack_user_agent(user_agent):
            from App_Core.models import SuspiciousAccess

            logger.warning(
                "Blocked attack User-Agent: %s from IP: %s",
                user_agent,
                client_ip(request),
            )
            record_suspicious_access(request, SuspiciousAccess.REASON_USER_AGENT)
            return HttpResponseForbidden()

        response = self.get_response(request)
        return response
