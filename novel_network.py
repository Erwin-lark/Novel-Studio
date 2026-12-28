"""Bounded public-web fetcher for the novel worker.

Resolve each hop once, reject non-public destinations, and pin the connection to
that IP. Never forward cookies, credentials, or system proxy settings.
"""
from __future__ import annotations
import http.client
import ipaddress
import os
import socket
import ssl
import time
from urllib.parse import urlsplit, urljoin, urlunsplit, quote

MAX_PAGE = 8 * 1024 * 1024
MAX_TOTAL = 150 * 1024 * 1024
MAX_REQUESTS = 3000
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
    for row in addresses:
        address = ipaddress.ip_address(row[4][0].split("%", 1)[0])
        if not address.is_global or address.is_multicast or address.is_unspecified or getattr(address, "ipv4_mapped", None):
            raise RuntimeError("网页读取不允许访问 局域网或其他非公网地址。")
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
            except (OSError, http.client.HTTPException) as exc:
                last = exc
                if attempt < retries:
                    time.sleep(min(2 ** attempt, 4))
        raise RuntimeError("网页连接失败，请检查网络和源站状态后重试。") from last

    def once(self, url, timeout):
        for _ in range(6):
            self.requests += 1
            if self.requests > MAX_REQUESTS:
                raise RuntimeError("本次任务网页请求过多，请分批处理。")
            parts, host, port, addresses = public_target(url)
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
                        raw = socket.socket(family, socktype, proto)
                        raw.settimeout(timeout)
                        raw.connect(address)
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
