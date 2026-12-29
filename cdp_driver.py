# -*- coding: utf-8 -*-
"""轻量 Edge / Chrome CDP 驱动。

用本机 Edge（或 Chrome）自带的 DevTools 协议完成浏览器自动化，替代 Playwright，
避免把整个 Node.js 运行时（约 96MB）打进分发包。
对外暴露的 API 刻意贴近 Playwright 的常用子集，便于业务代码平滑迁移。
"""

import base64
import json
import os
import socket
import subprocess
import time
import urllib.parse
import urllib.request

import websocket


class CDPError(RuntimeError):
    pass


# 优先 Edge，没有则回退到 Chrome；两者都原生支持 CDP，代码通用
_BROWSER_CANDIDATES = [
    ("Edge", "msedge.exe", [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]),
    ("Chrome", "chrome.exe", [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]),
]

_VIS_FN = (
    "(e=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);"
    "return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&s.opacity!=='0';})"
)

_UNSET = object()


def find_browser():
    """依次查找 Edge、Chrome 可执行文件，返回 (浏览器名, 路径)；都找不到返回 (None, None)。"""
    for name, exe, paths in _BROWSER_CANDIDATES:
        for p in paths:
            if p and os.path.isfile(p):
                return name, p
        try:
            import winreg

            key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, key) as k:
                        v = winreg.QueryValue(k, None)
                        if v and os.path.isfile(v):
                            return name, v
                except Exception:
                    pass
        except Exception:
            pass
    return None, None


def find_edge():
    """兼容旧调用：返回 Edge（或回退的 Chrome）可执行文件路径，找不到返回 None。"""
    return find_browser()[1]


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _http_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _looks_like_function(src):
    s = src.strip()
    if s.startswith("function") or s.startswith("async") or s.startswith("("):
        return "=>" in s or s.startswith("function") or s.startswith("async")
    return False


class _Session:
    """单个 CDP target 的同步会话：请求/响应 + 事件兜底处理。"""

    def __init__(self, ws_url, timeout=40):
        self._ws = websocket.create_connection(
            ws_url, timeout=timeout, enable_multithread=True, suppress_origin=True
        )
        self._id = 0
        self.closed = False

    def send(self, method, params=None, timeout=40):
        if self.closed:
            raise CDPError("CDP 连接已关闭")
        self._id += 1
        mid = self._id
        try:
            self._ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        except Exception as e:
            self.closed = True
            raise CDPError("发送 CDP 命令失败：%s" % e)
        end = time.time() + timeout
        while time.time() < end:
            try:
                raw = self._ws.recv()
            except Exception as e:
                self.closed = True
                raise CDPError("接收 CDP 响应失败：%s" % e)
            if not raw:
                self.closed = True
                raise CDPError("CDP 连接被关闭")
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise CDPError("%s 失败：%s" % (method, msg["error"]))
                return msg.get("result", {})
            method_name = msg.get("method") or ""
            # 原生对话框（alert/confirm）自动确认，避免阻塞页面
            if method_name == "Page.javascriptDialogOpening":
                try:
                    self._id += 1
                    self._ws.send(json.dumps({
                        "id": self._id,
                        "method": "Page.handleJavaScriptDialog",
                        "params": {"accept": True},
                    }))
                except Exception:
                    pass
        raise CDPError("等待 %s 响应超时（%.0f 秒）" % (method, timeout))

    def close(self):
        self.closed = True
        try:
            self._ws.close()
        except Exception:
            pass


class CDPLocator:
    """Playwright locator 的轻量等价实现。

    selector 支持 Playwright 的 :visible 扩展伪类（会被剥离后转为可见性过滤）。
    """

    def __init__(self, page, selector, index=None, has_text=None, raw_selector=None):
        self.page = page
        self.selector = selector
        self._raw = selector if raw_selector is None else raw_selector
        self._index = index
        self._has_text = has_text

    def _clone(self, index=_UNSET, has_text=_UNSET):
        return CDPLocator(
            self.page,
            self.selector,
            self._index if index is _UNSET else index,
            self._has_text if has_text is _UNSET else has_text,
            raw_selector=self._raw,
        )

    @property
    def first(self):
        return self._clone(index="first")

    @property
    def last(self):
        return self._clone(index="last")

    def nth(self, i):
        return self._clone(index=int(i))

    def filter(self, has_text=None, **kwargs):
        return self._clone(has_text=has_text)

    def _js(self, tail):
        """拼装“定位 + 操作”的完整 JS 表达式，tail 中用 _e 引用元素。"""
        css = self.selector.replace(":visible", "").strip()
        if not css:
            css = "*"
        parts = [
            "(()=>{",
            "const _vis=%s;" % _VIS_FN,
            "let _l=[...document.querySelectorAll(%s)];" % json.dumps(css),
        ]
        if ":visible" in self._raw:
            parts.append("_l=_l.filter(_vis);")
        if self._has_text is not None:
            parts.append(
                "_l=_l.filter(e=>((e.innerText||e.textContent||'')).includes(%s));"
                % json.dumps(self._has_text)
            )
        if self._index == "first":
            parts.append("const _e=_l.length?_l[0]:null;")
        elif self._index == "last":
            parts.append("const _e=_l.length?_l[_l.length-1]:null;")
        elif isinstance(self._index, int):
            parts.append("const _e=_l[%d]||null;" % self._index)
        else:
            parts.append("const _e=_l.length?_l[0]:null;")
        parts.append("return (%s);" % tail)
        parts.append("})()")
        return "".join(parts)

    def count(self):
        return int(self.page._eval_raw(self._js("_l.length")) or 0)

    def click(self, timeout=None, **kwargs):
        ok = self.page._eval_raw(
            self._js("_e?(_e.scrollIntoView({block:'center'}),_e.click(),true):false")
        )
        if not ok:
            raise CDPError("未找到可点击的元素：%s" % self.selector)
        return None

    def fill(self, value, timeout=None, **kwargs):
        tail = (
            "_e?(()=>{const p=(_e.tagName==='TEXTAREA')?window.HTMLTextAreaElement.prototype:"
            "window.HTMLInputElement.prototype;const s=Object.getOwnPropertyDescriptor(p,'value').set;"
            "_e.focus();s.call(_e,%s);_e.dispatchEvent(new Event('input',{bubbles:true}));"
            "_e.dispatchEvent(new Event('change',{bubbles:true}));return _e.value;})():''"
            % json.dumps(value)
        )
        self.page._eval_raw(self._js(tail))
        return None

    def input_value(self, timeout=None, **kwargs):
        return self.page._eval_raw(self._js("_e?(_e.value===undefined?'':String(_e.value)):''")) or ""

    def inner_text(self, timeout=None, **kwargs):
        return self.page._eval_raw(self._js("_e?(_e.innerText||''):''")) or ""

    def is_visible(self):
        return bool(self.page._eval_raw(self._js("_e?_vis(_e):false")))

    def get_attribute(self, name, timeout=None, **kwargs):
        return self.page._eval_raw(self._js("_e?_e.getAttribute(%s):null" % json.dumps(name)))

    def evaluate(self, script, arg=_UNSET, **kwargs):
        arg_js = "undefined" if arg is _UNSET else json.dumps(arg)
        tail = "_e?(%s)(_e,%s):null" % (script.strip(), arg_js)
        return self.page._eval_raw(self._js(tail))

    def scroll_into_view_if_needed(self, timeout=None, **kwargs):
        self.page._eval_raw(self._js("_e?(_e.scrollIntoView({block:'center'}),true):false"))
        return None

    def screenshot(self, timeout=None, **kwargs):
        rect = self.page._eval_raw(
            self._js("_e?(()=>{const r=_e.getBoundingClientRect();"
                     "return {x:r.x,y:r.y,w:r.width,h:r.height};})():null")
        )
        if not rect:
            raise CDPError("未找到需要截图的元素：%s" % self.selector)
        note = {
            "x": max(0.0, float(rect["x"])),
            "y": max(0.0, float(rect["y"])),
            "width": max(1.0, float(rect["w"])),
            "height": max(1.0, float(rect["h"])),
            "scale": 2,
        }
        res = self.page._session.send("Page.captureScreenshot", {"format": "png", "clip": note})
        return base64.b64decode(res["data"])


class CDPPage:
    """Playwright page 的轻量等价实现（常用子集）。"""

    def __init__(self, browser, target_id, ws_url):
        self._browser = browser
        self.target_id = target_id
        self._ws_url = ws_url
        self._session = None
        self._closed = False

    # ---- 连接管理 ----
    def _ensure(self):
        if self._session is None or self._session.closed:
            self._session = _Session(self._ws_url)
            try:
                self._session.send("Page.enable", timeout=15)
                self._session.send("Runtime.enable", timeout=15)
            except Exception:
                pass
        return self._session

    @property
    def _s(self):
        return self._ensure()

    def _wait_ready(self, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.evaluate("document.readyState") in ("interactive", "complete"):
                    return True
            except Exception:
                pass
            time.sleep(0.15)
        return False

    # ---- 页面操作 ----
    def goto(self, url, wait_until=None, timeout=60000):
        try:
            self._s.send("Page.navigate", {"url": url}, timeout=min(timeout / 1000.0, 40))
        except CDPError:
            # CAS 登录链路的重定向可能让 navigate 返回中断错误，继续等待页面就绪即可
            pass
        self._wait_ready(timeout / 1000.0)
        return None

    def reload(self, wait_until=None, timeout=30000):
        try:
            self._s.send("Page.reload", {}, timeout=min(timeout / 1000.0, 40))
        except CDPError:
            pass
        self._wait_ready(timeout / 1000.0)
        return None

    def set_content(self, html, wait_until=None):
        url = "data:text/html;charset=utf-8," + urllib.parse.quote(html)
        self.goto(url, timeout=20000)
        return None

    @property
    def url(self):
        try:
            return self.evaluate("location.href") or ""
        except Exception:
            return ""

    def title(self):
        try:
            return self.evaluate("document.title") or ""
        except Exception:
            return ""

    def content(self):
        try:
            return self.evaluate("document.documentElement.outerHTML") or ""
        except Exception:
            return ""

    def inner_text(self, selector="body", timeout=None):
        if selector in (None, "body"):
            return self.evaluate("document.body?document.body.innerText:''") or ""
        return self.locator(selector).inner_text()

    def evaluate(self, script, arg=_UNSET, await_promise=True):
        arg_js = "undefined" if arg is _UNSET else json.dumps(arg)
        if _looks_like_function(script):
            expr = "(async()=>{const __f=(%s);return await __f(%s);})()" % (script.strip(), arg_js)
        else:
            expr = "(async()=>(%s))()" % script.strip()
        return self._run(expr, await_promise)

    def _run(self, expr, await_promise=True, timeout=30):
        """直接执行完整的 JS 表达式（内部使用，不再做函数/表达式判别）。"""
        res = self._s.send(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": bool(await_promise)},
            timeout=timeout,
        )
        if res.get("exceptionDetails"):
            raise CDPError("页面脚本执行出错：%s" % str(res["exceptionDetails"])[:300])
        return (res.get("result") or {}).get("value")

    def _eval_raw(self, expr, await_promise=True, timeout=30):
        """把给定表达式当整体求值（供 Locator 拼装好的 IIFE 使用）。"""
        return self._run("(async()=>(%s))()" % expr.strip(), await_promise, timeout)

    def locator(self, selector):
        return CDPLocator(self, selector)

    def query_selector(self, selector):
        return self.locator(selector).first if self.locator(selector).count() else None

    def query_selector_all(self, selector):
        return [self.locator(selector).nth(i) for i in range(self.locator(selector).count())]

    def wait_for_selector(self, selector, timeout=10000, state=None):
        end = time.time() + timeout / 1000.0
        loc = self.locator(selector)
        while time.time() < end:
            try:
                if loc.count() > 0:
                    return loc.first
            except Exception:
                pass
            time.sleep(0.15)
        raise CDPError("等待元素超时：%s" % selector)

    def screenshot(self, path=None, timeout=None, **kwargs):
        res = self._s.send("Page.captureScreenshot", {"format": "png"})
        data = base64.b64decode(res["data"])
        if path:
            try:
                with open(path, "wb") as f:
                    f.write(data)
            except Exception:
                pass
        return data

    def is_closed(self):
        if self._closed:
            return True
        if self._session is not None and self._session.closed:
            # 尝试重连；连不上视为已关闭
            try:
                self._ensure()
                return False
            except Exception:
                self._closed = True
        return self._closed

    def close(self):
        self._closed = True
        if self._session:
            self._session.close()


class CDPBrowser:
    """启动并管理一个带调试端口的 Edge / Chrome 实例。"""

    def __init__(self, edge_path=None, window_args=None, extra_args=None):
        self.browser_name = "Edge"
        self.edge_path = edge_path
        if not self.edge_path:
            self.browser_name, self.edge_path = find_browser()
        self.window_args = list(window_args or [])
        self.extra_args = list(extra_args or [])
        self.proc = None
        self.port = None
        self.profile_dir = None
        self._pages = []
        self._targets = {}

    def start(self, timeout=30):
        if not self.edge_path:
            raise CDPError("未找到 Microsoft Edge 或 Google Chrome，请确认系统已安装 Edge 或 Chrome 浏览器。")
        self.port = _free_port()
        import tempfile

        self.profile_dir = tempfile.mkdtemp(prefix="zzu_edge_profile_")
        args = [
            self.edge_path,
            "--remote-debugging-port=%d" % self.port,
            "--user-data-dir=" + self.profile_dir,
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--disable-features=Translate,msEdgeIdentityFeature",
        ] + self.window_args + self.extra_args + ["about:blank"]
        self.proc = subprocess.Popen(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        end = time.time() + timeout
        while time.time() < end:
            try:
                _http_json("http://127.0.0.1:%d/json/version" % self.port, timeout=2)
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise CDPError(
                "%s 调试端口启动超时，可能是浏览器启动失败或被安全软件拦截。"
                % self.browser_name
            )
        self.refresh()
        return self

    def refresh(self):
        """刷新页面 target 列表，发现新标签页时创建对应 CDPPage。"""
        try:
            raw = _http_json("http://127.0.0.1:%d/json/list" % self.port, timeout=3)
        except Exception:
            return self._pages
        alive_ids = set()
        for t in raw:
            if t.get("type") != "page":
                continue
            url = t.get("url") or ""
            if url.startswith("devtools://"):
                continue
            tid = t.get("id")
            if not tid:
                continue
            alive_ids.add(tid)
            if tid not in self._targets:
                page = CDPPage(self, tid, t.get("webSocketDebuggerUrl"))
                self._targets[tid] = page
                self._pages.append(page)
        self._pages = [p for p in self._pages if p.target_id in alive_ids and not p.is_closed()]
        return self._pages

    @property
    def pages(self):
        return self.refresh()

    def new_page(self):
        before = {p.target_id for p in self._pages}
        self.refresh()
        for p in self._pages:
            if p.target_id not in before:
                return p
        return self._pages[-1] if self._pages else None

    def close(self):
        for p in list(self._pages):
            try:
                p.close()
            except Exception:
                pass
        self._pages = []
        self._targets = {}
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        if self.profile_dir:
            import shutil

            try:
                shutil.rmtree(self.profile_dir, ignore_errors=True)
            except Exception:
                pass
