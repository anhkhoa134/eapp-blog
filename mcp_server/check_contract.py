#!/usr/bin/env python
"""Đối chiếu các endpoint mà tool MCP dùng với OpenAPI thật của server.

    python check_contract.py                              # dùng BLOG_API_BASE_URL + BLOG_API_TOKEN
    python check_contract.py --base-url http://127.0.0.1:8000 --token <key>
    python check_contract.py --schema-file openapi.json   # đọc schema đã tải sẵn

Báo: endpoint thiếu (MISSING), thiếu tham số query/trường body (MISMATCH), endpoint có trong schema mà chưa tool
nào dùng. Mã thoát 0 khi khớp hết, 1 khi có thiếu/lệch, 2 khi không tải được schema.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

from blog_mcp.client import ApiError, error_message, normalize_base_url  # noqa: E402
from blog_mcp.contract_check import check_schema, format_report  # noqa: E402


def load_schema(args: argparse.Namespace) -> dict:
    if args.schema_file:
        return json.loads(Path(args.schema_file).read_text(encoding='utf-8'))
    if not args.base_url or not args.token:
        raise ApiError('Need --base-url and --token (or BLOG_API_BASE_URL / BLOG_API_TOKEN), or --schema-file.')
    url = normalize_base_url(args.base_url) + '/schema/'
    try:
        response = httpx.get(
            url,
            params={'format': 'json'},
            headers={'Authorization': f'Token {args.token}', 'Accept': 'application/json'},
            timeout=60,
        )
    except httpx.HTTPError as exc:
        raise ApiError(f'Cannot reach {url}: {exc}') from exc
    if response.status_code >= 400:
        try:
            body = response.json()
        except ValueError:
            body = None
        raise ApiError(error_message('GET', '/schema/', response.status_code, body, response.headers))
    return response.json()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base-url', default=os.environ.get('BLOG_API_BASE_URL'))
    parser.add_argument('--token', default=os.environ.get('BLOG_API_TOKEN'))
    parser.add_argument('--schema-file', help='OpenAPI JSON file instead of downloading it.')
    parser.add_argument('--json', action='store_true', help='Machine-readable output.')
    args = parser.parse_args(argv)

    try:
        schema = load_schema(args)
    except ApiError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2

    report = check_schema(schema)
    if args.json:
        print(json.dumps({
            'ok': report.ok,
            'endpoints': [
                {
                    'method': r.endpoint.method,
                    'path': '/api/v1' + r.endpoint.path,
                    'tools': list(r.endpoint.tools),
                    'found': r.found,
                    'problems': r.problems,
                }
                for r in report.endpoints
            ],
            'unused': report.unused,
        }, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    return 0 if report.ok else 1


if __name__ == '__main__':
    sys.exit(main())
