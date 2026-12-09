"""So hợp đồng endpoint (`contract.ENDPOINTS`) với OpenAPI thật của server (drf-spectacular)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .contract import ENDPOINTS, Endpoint

PAGINATION_PARAMS = ('page', 'page_size')
_PARAM_RE = re.compile(r'\{[^}]+\}')


def path_key(path: str) -> str:
    """`/api/v1/posts/{pk}/` và `/posts/{id}/` -> `/posts/{}/` (tên tham số path không quan trọng)."""
    if path.startswith('/api/v1/'):
        path = path[len('/api/v1'):]
    if not path.endswith('/'):
        path += '/'
    return _PARAM_RE.sub('{}', path)


@dataclass
class EndpointReport:
    endpoint: Endpoint
    found: bool
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.found and not self.problems


@dataclass
class ContractReport:
    endpoints: list[EndpointReport]
    unused: list[str]  # "METHOD /path/" có trong schema nhưng chưa tool nào dùng

    @property
    def missing(self) -> list[EndpointReport]:
        return [r for r in self.endpoints if not r.found]

    @property
    def mismatched(self) -> list[EndpointReport]:
        return [r for r in self.endpoints if r.found and r.problems]

    @property
    def ok(self) -> bool:
        return not self.missing and not self.mismatched


class _Resolver:
    def __init__(self, schema: dict[str, Any]):
        self.schema = schema

    def resolve(self, node: Any, depth: int = 0) -> dict[str, Any]:
        if not isinstance(node, dict) or depth > 20:
            return {}
        if '$ref' in node:
            ref = node['$ref']
            if not ref.startswith('#/'):
                return {}
            target: Any = self.schema
            for part in ref[2:].split('/'):
                target = target.get(part, {}) if isinstance(target, dict) else {}
            return self.resolve(target, depth + 1)
        return node

    def properties(self, node: Any, depth: int = 0) -> dict[str, Any]:
        node = self.resolve(node, depth)
        props: dict[str, Any] = dict(node.get('properties') or {})
        for key in ('allOf', 'oneOf', 'anyOf'):
            for sub in node.get(key) or []:
                props.update(self.properties(sub, depth + 1))
        return props


def _operation_index(schema: dict[str, Any]) -> dict[tuple[str, str], tuple[str, dict[str, Any]]]:
    index = {}
    for raw_path, item in (schema.get('paths') or {}).items():
        for method, operation in (item or {}).items():
            if method.upper() in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE') and isinstance(operation, dict):
                shared = item.get('parameters') or []
                op = dict(operation)
                op['parameters'] = list(shared) + list(operation.get('parameters') or [])
                index[(method.upper(), path_key(raw_path))] = (raw_path, op)
    return index


def check_endpoint(endpoint: Endpoint, operation: dict[str, Any], resolver: _Resolver) -> list[str]:
    problems: list[str] = []
    query_names = {
        resolver.resolve(p).get('name')
        for p in operation.get('parameters') or []
        if resolver.resolve(p).get('in') == 'query'
    }
    wanted_query = list(endpoint.query) + (list(PAGINATION_PARAMS) if endpoint.paginated else [])
    missing_query = [name for name in wanted_query if name not in query_names]
    if missing_query:
        problems.append(f"query params not in schema: {', '.join(missing_query)}")

    if endpoint.body:
        content = (operation.get('requestBody') or {}).get('content') or {}
        if not content:
            problems.append(f"no request body in schema (tools send: {', '.join(endpoint.body)})")
        else:
            if endpoint.multipart and 'multipart/form-data' not in content:
                problems.append(f"multipart/form-data not accepted (content types: {', '.join(content)})")
            fields: dict[str, Any] = {}
            for media in content.values():
                fields.update(resolver.properties(media.get('schema')))
            unknown = [name for name in endpoint.body if name not in fields]
            read_only = [name for name in endpoint.body if fields.get(name, {}).get('readOnly')]
            if unknown:
                problems.append(f"body fields not in schema: {', '.join(unknown)}")
            if read_only:
                problems.append(f"body fields are read-only: {', '.join(read_only)}")
    return problems


def check_schema(schema: dict[str, Any]) -> ContractReport:
    resolver = _Resolver(schema)
    index = _operation_index(schema)
    reports = []
    used = set()
    for endpoint in ENDPOINTS:
        key = (endpoint.method, path_key(endpoint.path))
        used.add(key)
        if key not in index:
            reports.append(EndpointReport(endpoint, found=False))
            continue
        _, operation = index[key]
        reports.append(EndpointReport(endpoint, found=True, problems=check_endpoint(endpoint, operation, resolver)))
    unused = sorted(f"{method} {raw}" for (method, key), (raw, _) in index.items() if (method, key) not in used)
    return ContractReport(reports, unused)


def format_report(report: ContractReport) -> str:
    lines = []
    for r in report.endpoints:
        tools = ', '.join(r.endpoint.tools)
        label = f"{r.endpoint.method:6} /api/v1{r.endpoint.path}"
        if not r.found:
            lines.append(f"MISSING   {label}  (tools: {tools})")
        elif r.problems:
            lines.append(f"MISMATCH  {label}  (tools: {tools})")
            lines.extend(f"            - {p}" for p in r.problems)
        else:
            lines.append(f"ok        {label}")
    if report.unused:
        lines.append('')
        lines.append('In schema but not used by any tool:')
        lines.extend(f"  {item}" for item in report.unused)
    lines.append('')
    total = len(report.endpoints)
    lines.append(
        f"{total - len(report.missing) - len(report.mismatched)}/{total} ok, "
        f"{len(report.missing)} missing, {len(report.mismatched)} mismatched."
    )
    return '\n'.join(lines)
