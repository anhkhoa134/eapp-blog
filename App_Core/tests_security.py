"""Kiểm tra SecurityMiddleware: mở SEO/agent, vẫn chặn path/scanner tấn công."""
from django.test import SimpleTestCase, RequestFactory, override_settings

from App_Core.middleware import SecurityMiddleware, _is_attack_user_agent


def _ok(_request):
    from django.http import HttpResponse
    return HttpResponse('ok')


@override_settings(ROOT_URLCONF='Project.urls')
class SecurityMiddlewareUserAgentTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = SecurityMiddleware(_ok)

    def _get(self, path='/', user_agent=''):
        request = self.factory.get(path, HTTP_USER_AGENT=user_agent)
        return self.middleware(request)

    def test_seo_and_automation_user_agents_are_allowed(self):
        allowed = [
            'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
            'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Googlebot/2.1; +http://www.google.com/bot.html) Chrome/W.X.Y.Z Safari/537.36',
            'Googlebot-Image/1.0',
            'Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)',
            'Mozilla/5.0 (compatible; DuckDuckBot/1.0; +http://duckduckgo.com/duckduckbot.html)',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15 (Applebot/0.1)',
            'GPTBot',
            'ClaudeBot',
            'PerplexityBot',
            'CCBot/2.0 (https://commoncrawl.org/faq/)',
            'curl/8.5.0',
            'Wget/1.21',
            'python-requests/2.31.0',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            '',
        ]
        for ua in allowed:
            with self.subTest(ua=ua):
                self.assertFalse(_is_attack_user_agent(ua), ua)
                resp = self._get('/', ua)
                self.assertEqual(resp.status_code, 200, ua)
                self.assertEqual(resp.content, b'ok')

    def test_attack_scanner_user_agents_are_forbidden(self):
        blocked = [
            'sqlmap/1.7',
            'Nikto/2.1.6',
            'Nmap Scripting Engine',
            'masscan/1.3',
            'ZAPROXY',
            'OWASP ZAP',
            'BurpSuite Professional',
            'nuclei',
            'acunetix',
        ]
        for ua in blocked:
            with self.subTest(ua=ua):
                self.assertTrue(_is_attack_user_agent(ua), ua)
                resp = self._get('/', ua)
                self.assertEqual(resp.status_code, 403, ua)

    def test_suspicious_paths_still_return_404(self):
        resp = self._get('/wp-admin/config.php', 'Mozilla/5.0')
        self.assertEqual(resp.status_code, 404)

    def test_allowed_public_seo_files_bypass_path_block(self):
        for path in ('/robots.txt', '/sitemap.xml', '/llms.txt'):
            with self.subTest(path=path):
                resp = self._get(path, 'Googlebot')
                self.assertEqual(resp.status_code, 200, path)
