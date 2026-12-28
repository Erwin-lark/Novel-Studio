"""Private, single-instance OpenAI-compatible chat completions settings."""
import http.client
import json
from pathlib import Path
import secrets
import threading
from urllib.parse import urlsplit

from books import BookError, atomic_json


class Gateway:
    def __init__(self, root):
        self.path = Path(root) / 'settings.json'
        self.lock = threading.Lock()
        # Bind in-memory follow-ups to one gateway, including across web tabs.
        self.session = secrets.token_hex(16)

    def _read(self):
        return json.loads(self.path.read_text('utf-8')) if self.path.exists() else {}

    def public(self):
        with self.lock:
            data = self._read()
            return dict(url=data.get('url', ''), model=data.get('model', ''), has_key=bool(data.get('key')))

    def save(self, data):
        with self.lock:
            if data.get('clear') is True:
                self.path.unlink(missing_ok=True)
                self.session = secrets.token_hex(16)
            else:
                url, model = data['url'].strip().rstrip('/'), data['model'].strip()
                old = self._read()
                key = data.get('key', '').strip()
                if not key and url == old.get('url') and data.get('clear_key') is not True:
                    key = old.get('key', '')
                self.validate(url, model, key)
                # Only edit known fields. A newer client may have saved other preferences.
                updated = dict(old, url=url, model=model, key=key)
                atomic_json(self.path, updated)
                if updated != old:
                    self.session = secrets.token_hex(16)
        return self.public()

    @staticmethod
    def validate(url, model, key):
        parts = urlsplit(url)
        if (not parts.hostname or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment or len(url) > 1024 or '\\' in url
                or not url.isascii() or any(ord(c) <= 32 or ord(c) >= 127 for c in url)
                or not (parts.scheme == 'https' or (parts.scheme == 'http' and
                        parts.hostname in {'localhost', '127.0.0.1', '::1'}))):
            raise BookError('请输入不含账号、参数或密钥的 HTTPS API 地址。本机回环地址可用 HTTP。')
        if not model or len(model) > 160 or not model.isprintable():
            raise BookError('请填写模型名。')
        if key and (len(key) > 4096 or not key.isascii() or not key.isprintable() or ' ' in key
                    or key in url or key in model):
            raise BookError('请单独填写有效的 API Key。')
        return parts

    def complete(self, messages, *, session=None):
        with self.lock:
            if session is not None and session != self.session:
                raise BookError('Agent 设置已更改，请开始新对话。')
            config = self._read()
        if not config:
            raise BookError('请先打开 Agent 设置，填写 API 地址和模型名。')
        key = config.get('key', '')
        parts = self.validate(config.get('url', ''), config.get('model', ''), key)
        endpoint = parts.path if parts.path.endswith('/chat/completions') else parts.path + '/chat/completions'
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Authorization'] = 'Bearer ' + key
        payload = json.dumps(dict(model=config['model'], messages=messages, stream=False), ensure_ascii=False).encode()
        if len(payload) > 512 * 1024:
            raise BookError('范围过大，请缩小到单章。')
        cls = http.client.HTTPSConnection if parts.scheme == 'https' else http.client.HTTPConnection
        connection = cls(parts.hostname, parts.port, timeout=60)
        try:
            # A redirect must never forward the key to another host.
            connection.request('POST', endpoint, payload, headers)
            response = connection.getresponse()
            if response.status != 200:
                raise BookError('网关请求失败（HTTP %d），请核对地址、密钥和模型。' % response.status)
            raw = response.read(256 * 1024 + 1)
            content = json.loads(raw)['choices'][0]['message']['content']
            if (not isinstance(content, str) or not content.strip() or len(raw) > 256 * 1024
                    or (key and key in content)):
                raise ValueError()
            return content
        except BookError:
            raise
        except (ValueError, OSError, KeyError, IndexError, TypeError, http.client.HTTPException):
            raise BookError('无法读取模型响应，请检查网络和 Chat Completions 接口。') from None
        finally:
            connection.close()

    def test(self):
        self.complete([dict(role='user', content='Reply only OK.')])
        return {'ok': True}
