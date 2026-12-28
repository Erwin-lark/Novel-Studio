"""Bounded public-web fetcher for the novel worker.

Resolve each hop once, reject non-public destinations, and pin the connection to
that IP. Never forward cookies, credentials, or system proxy settings.
"""
from __future__ import annotations
from contextlib import closing
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from urllib.parse import urlsplit, urljoin, urlunsplit, quote

MAX_PAGE = 8 * 1024 * 1024
MAX_TOTAL = 150 * 1024 * 1024
MAX_REQUESTS = 3000
BENCHMARK = ipaddress.ip_network('198.18.0.0/15')
DNS_HOST = 'cloudflare-dns.com'
DNS_IP = '1.1.1.1'
DNS_LIMIT = 64 * 1024
_URL_PREFIX_RE = re.compile(r'^(?:网址|链接|地址|网页地址|目录地址|原文链接|URL)\s*[:：]\s*', re.IGNORECASE)
_URL_WRAPPERS = (('<', '>'), ('"', '"'), ("'", "'"), ('「', '」'), ('【', '】'), ('(', ')'), ('（', '）'))
_SCHEME_RE = re.compile(r'^([a-zA-Z][a-zA-Z0-9+.-]*)://')
_NON_HTTP_SCHEME_RE = re.compile(r'^(?:javascript|data|vbscript|file|ftp|mailto|tel|about|blob):', re.IGNORECASE)


def normalize_public_url(url):
    """Normalize user-entered public web URLs by defaulting schemeless inputs to HTTPS."""
    if not isinstance(url, str):
        raise RuntimeError("网址格式不正确。")
    text = re.sub(r'[\u200b-\u200d\ufeff]', '', url).strip()
    text = _URL_PREFIX_RE.sub('', text).strip()
    for left, right in _URL_WRAPPERS:
        if len(text) >= 2 and text.startswith(left) and text.endswith(right):
            text = text[len(left):-len(right)].strip()
            break
    if not text:
        raise RuntimeError("请输入公开目录或章节的网址。")
    if len(text) > 4096 or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in text):
        raise RuntimeError("网址格式不正确，不能包含空格或换行。")
    if text.startswith('//'):
        text = 'https:' + text
    else:
        scheme_match = _SCHEME_RE.match(text)
        if scheme_match:
            scheme = scheme_match.group(1).lower()
            if scheme not in {'http', 'https'}:
                raise RuntimeError("网页读取仅支持 HTTP 或 HTTPS 公开网址。")
            text = scheme + text[len(scheme_match.group(1)):]
        elif _NON_HTTP_SCHEME_RE.match(text):
            raise RuntimeError("网页读取仅支持 HTTP 或 HTTPS 公开网址。")
        else:
            text = 'https://' + text
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise RuntimeError("请输入不含账号密码的 HTTP/HTTPS 网页地址。")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise RuntimeError("网址端口不正确。") from exc
    if port not in {80, 443}:
        raise RuntimeError("网页读取仅支持标准 HTTP/HTTPS 端口。")
    host = parts.hostname
    if host.isdigit() or ('.' not in host and ':' not in host) or host.startswith('.') or host.endswith('.') or '..' in host:
        raise RuntimeError("请输入完整的公开网页网址，例如 example.com/... 或 https://example.com/...")
    return text


def proxy_address():
    value = os.environ.get("NOVEL_HTTP_PROXY", "")
    if not value:
        return None
    proxy = urlsplit(value)
    if proxy.scheme != "http" or not proxy.hostname or proxy.username or proxy.password:
        raise RuntimeError("服务器的网页出口配置无效。")
    return proxy.hostname, proxy.port or 80


def resolve_public(host, port):
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def public_ip(value):
    ip = ipaddress.ip_address(value)
    if (not ip.is_global or ip.is_reserved or ip.is_multicast or ip.is_unspecified or ip.is_link_local
            or getattr(ip, 'ipv4_mapped', None) or getattr(ip, 'sixtofour', None)):
        raise RuntimeError('网页读取不允许访问局域网或其他非公网地址，请使用公开网页网址。')
    return ip


def direct_socket(family, socktype, proto, address, timeout):
    expected = public_ip(address[0])
    raw = socket.socket(family, socktype, proto)
    try:
        raw.settimeout(timeout)
        raw.connect(address)
        peer = raw.getpeername()
        if public_ip(peer[0]) != expected or peer[1] != address[1]:
            raise RuntimeError('网页连接目标与解析结果不符，请检查网络后重试。')
        return raw
    except BaseException:
        raw.close()
        raise


def public_hostname(host):
    # Never forward literals, search-domain names or local/special-use suffixes.
    if len(host) > 253 or host.rsplit('.', 1)[-1] in {
        'arpa', 'local', 'localdomain', 'localhost', 'home', 'lan', 'internal', 'onion',
        'test', 'invalid', 'example', 'alt'
    }:
        return False
    return re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host) is not None


def dns_answers(document, host, record_type):
    question, = document['Question']
    if (document['Status'] != 0 or document['TC'] is not False or question['type'] != record_type
            or question['name'].lower().rstrip('.') != host):
        raise ValueError('Invalid DNS response')
    addresses = []
    name = host
    for answer in document.get('Answer', []):
        if answer['name'].lower().rstrip('.') != name:
            raise ValueError('Unrelated DNS answer')
        if answer['type'] == 5:  # CNAME
            name = answer['data'].lower().rstrip('.')
            if not public_hostname(name) or addresses:
                raise ValueError('Invalid alias')
            continue
        if not isinstance(answer['data'], str) or '%' in answer['data']:
            raise ValueError('Invalid DNS address')
        ip = public_ip(answer['data'])
        if answer['type'] != record_type or ip.version != (4 if record_type == 1 else 6):
            raise ValueError('Wrong address family')
        addresses.append(str(ip))
    return addresses


def resolve_virtual_host(host, port):
    # A virtual DNS address is never a connection target. Ask only for the name,
    # over authenticated TLS to a fixed public resolver. Validate both families.
    addresses = []
    context = ssl.create_default_context()
    try:
        for record_type, label in ((1, 'A'), (28, 'AAAA')):
            with closing(http.client.HTTPConnection(DNS_HOST, 443, timeout=5)) as conn:
                with direct_socket(socket.AF_INET, socket.SOCK_STREAM, 0, (DNS_IP, 443), 5) as raw:
                    conn.sock = context.wrap_socket(raw, server_hostname=DNS_HOST)
                    conn.request('GET', f'/dns-query?name={host}&type={label}',
                                 headers={'Accept': 'application/dns-json'})
                    response = conn.getresponse()
                    if response.status != 200:
                        raise ValueError('DNS service unavailable')
                    data = response.read(DNS_LIMIT + 1)
                    if len(data) > DNS_LIMIT:
                        raise ValueError('Oversized DNS response')
                    addresses.extend(dns_answers(json.loads(data), host, record_type))
        if not addresses:
            raise ValueError('No public addresses')
        return [socket.getaddrinfo(ip, port, type=socket.SOCK_STREAM, flags=socket.AI_NUMERICHOST)[0]
                for ip in dict.fromkeys(addresses)]
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise RuntimeError('网络返回了虚拟地址，无法核实公网地址。请检查网络后重试，或换用可直连的公开 HTTPS 网址。') from exc


def public_target(url):
    if not isinstance(url, str) or len(url) > 4096 or any(ord(c) < 32 for c in url):
        raise RuntimeError("网址格式不正确。")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise RuntimeError("请输入不含账号密码的 HTTP/HTTPS 网页地址。")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise RuntimeError("网址端口不正确。") from exc
    if port not in {80, 443}:
        raise RuntimeError("网页读取仅支持标准 HTTP/HTTPS 端口。")
    host = parts.hostname.encode("idna").decode("ascii")
    try:
        addresses = resolve_public(host, port)
    except socket.gaierror as exc:
        raise RuntimeError("无法解析网页地址，请检查网址或网络后重试。") from exc
    if not addresses:
        raise RuntimeError("无法解析网页地址。")
    if (public_hostname(host) and all(ipaddress.ip_address(row[4][0]) in BENCHMARK for row in addresses)
            and not proxy_address()):
        if parts.scheme == 'http' and parts.port in (None, 80):
            # Revalidate the HTTPS target from scratch. Never send HTTP to a virtual address.
            return public_target(parts._replace(scheme='https', netloc=host).geturl())
        if parts.scheme == 'https' and port == 443:
            addresses = resolve_virtual_host(host, port)
    for row in addresses:
        public_ip(row[4][0])
    return parts, host, port, addresses


class PublicFetcher:
    def __init__(self, core):
        self.core, self.total, self.requests = core, 0, 0
        self.last_request = 0.0

    def fetch(self, url, timeout=30, retries=2):
        last = None
        for attempt in range(min(max(int(retries), 0), 2) + 1):
            try:
                return self.once(url, min(max(int(timeout), 1), 45))
            except self.core.ManualVerificationRequired:
                raise
            except ssl.SSLCertVerificationError as exc:
                raise RuntimeError('网页 HTTPS 证书验证失败，请核对网址或稍后重试。') from exc
            except (OSError, http.client.HTTPException) as exc:
                last = exc
                if attempt < retries:
                    time.sleep(min(2 ** attempt, 4))
        raise RuntimeError("网页连接失败，请检查网络和源站状态后重试。") from last

    def once(self, url, timeout):
        upgraded = False
        for _ in range(6):
            self.requests += 1
            if self.requests > MAX_REQUESTS:
                raise RuntimeError("本次任务网页请求过多，请分批处理。")
            parts, host, port, addresses = public_target(url)
            if parts.scheme != urlsplit(url).scheme:
                upgraded = True
                url = parts.geturl()
            pause = .8 - (time.monotonic() - self.last_request)
            if pause > 0:
                time.sleep(pause)
            self.last_request = time.monotonic()
            connected = None
            proxy = proxy_address()
            for family, socktype, proto, _, address in addresses:
                raw = None
                tunnel = None
                try:
                    if proxy:
                        tunnel = http.client.HTTPConnection(*proxy, timeout=timeout)
                        destination = address[0]
                        tunnel.set_tunnel(destination, port)
                        tunnel.connect()
                        raw, tunnel.sock = tunnel.sock, None
                    else:
                        raw = direct_socket(family, socktype, proto, address, timeout)
                    connected = raw
                    break
                except (OSError, http.client.HTTPException):
                    if raw:
                        raw.close()
                finally:
                    if tunnel:
                        tunnel.close()
            if connected is None:
                raise OSError("无法连接目标网页")
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
            try:
                if parts.scheme == "https":
                    connected = ssl.create_default_context().wrap_socket(connected, server_hostname=host)
                conn.sock = connected
                path = urlunsplit(("", "", quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~"), quote(parts.query, safe="%:@!$&'()*+,;=/?-._~"), ""))
                conn.request("GET", path, headers={"Host": parts.netloc, "User-Agent": self.core.USER_AGENT,
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7", "Accept-Encoding": "identity"})
                response = conn.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.getheader("Location")
                    if not location:
                        raise RuntimeError("网页重定向缺少目标地址。")
                    url = urljoin(url, location)
                    if upgraded and urlsplit(url).scheme != 'https':
                        raise RuntimeError('网页升级到 HTTPS 后不允许重定向到不安全的网址。')
                    continue
                if response.status >= 400:
                    raise RuntimeError("网页返回 HTTP " + str(response.status))
                chunks = []
                size = 0
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    size += len(chunk); self.total += len(chunk)
                    if size > MAX_PAGE or self.total > MAX_TOTAL:
                        raise RuntimeError("网页内容超过本次任务的大小限制。")
                    chunks.append(chunk)
                if response.getheader("Content-Encoding", "identity").lower() not in {"identity", ""}:
                    raise RuntimeError("网站未返回可直接读取的页面，请换用正文或目录地址。")
                document = self.core.decode_response(b"".join(chunks), response.getheader("Content-Type", ""))
                self.core.ensure_not_verification_page(document, url)
                return document
            finally:
                conn.close()
                connected.close()
        raise RuntimeError("网页重定向次数过多。")
