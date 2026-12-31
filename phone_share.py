"""Send files to and from a phone over the local network. Standard library only.

The server listens on one local address, only while a share is open. Every
address contains a random 128-bit token. Only the chosen files are served, and
uploads can only create new files inside one receive folder.
"""
from __future__ import annotations

from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import threading
import time
import zipfile

from output_policy import unique_path

LOG = logging.getLogger("DropFlow.Phone")
CHUNK = 256 * 1024
SPARE_DISK = 300 * 1024 * 1024
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def readable_size(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def parse_range(header, size):
    """Return (start, end) inclusive, None for a full reply, or False if invalid."""
    if not header:
        return None
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
    if not match or match.group(0) == "bytes=-":
        return None
    first, last = match.groups()
    if first:
        start, end = int(first), min(int(last) if last else size - 1, size - 1)
    else:
        start, end = max(0, size - int(last)), size - 1
    return (start, end) if start <= end and start < size else False


def safe_name(name):
    """A plain file name that is valid on Windows and never contains a folder."""
    name = re.split(r"[/\\]", str(name))[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]', "_", name).strip(" .")
    stem, dot, suffix = name.rpartition(".")
    if not dot:
        stem, suffix = name, ""
    stem = stem[:120].rstrip(" .") or "file"
    if stem.split(".")[0].upper() in RESERVED:
        stem = "_" + stem
    return stem + (f".{suffix[:20]}" if suffix else "")


def attachment(name):
    plain = re.sub(r'[^A-Za-z0-9._ -]', "_", name) or "file"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


class _Unseekable:
    """Lets zipfile stream straight to the phone, without a temporary file."""
    def __init__(self, raw, touch):
        self.raw, self.touch = raw, touch

    def write(self, data):
        self.raw.write(data)
        self.touch()
        return len(data)

    def flush(self):
        self.raw.flush()


def _zip_entries(paths):
    used = set()
    for path in paths:
        root = path.name
        number = 1
        while root.casefold() in used:
            root = f"{path.stem} ({number}){path.suffix}"
            number += 1
        used.add(root.casefold())
        if path.is_file():
            yield path, root
            continue
        for folder, _dirs, files in os.walk(path):
            for name in sorted(files):
                item = Path(folder) / name
                if not item.is_symlink():
                    yield item, str(Path(root) / item.relative_to(path)).replace("\\", "/")


PAGE = """<!doctype html><html lang="{lang}" dir="{dir}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DropFlow</title><style>
:root{{color-scheme:light dark;--bg:#f3f5fa;--card:#fff;--fg:#182237;--sub:#59677d;--ac:#5944d6;--on:#fff;--ok:#15803d;--bad:#b91c1c}}
@media(prefers-color-scheme:dark){{:root{{--bg:#11131c;--card:#1b1e2b;--fg:#eef0f7;--sub:#a1a9be;--ac:#b5a0ff;--on:#15131f;--ok:#a6e3a1;--bad:#f38ba8}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:17px/1.45 system-ui,sans-serif}}
main{{max-width:560px;margin:auto;padding:28px 18px 40px}}h1{{font-size:24px;margin:0 0 4px}}section+section{{margin-top:38px}}p{{color:var(--sub);margin:0 0 18px}}
a,li{{display:flex;align-items:center;gap:14px;text-decoration:none;color:inherit;background:var(--card);border-radius:14px;padding:16px;margin:10px 0;min-height:60px}}
a span,li span{{flex:1;overflow-wrap:anywhere}}small{{color:var(--sub);white-space:nowrap}}.ok{{color:var(--ok)}}.bad{{color:var(--bad)}}
.all,.pick{{background:var(--ac);color:var(--on);font-weight:650;justify-content:center;text-align:center}}.all span{{flex:none}}
.picks{{display:flex;gap:10px}}.pick{{flex:1;border-radius:14px;padding:16px 10px;cursor:pointer}}.pick:focus-within{{outline:3px solid var(--fg);outline-offset:2px}}
button.pick{{font:inherit;font-weight:650;border:2px solid var(--ac)}}.done{{background:none;color:var(--ac)}}button:disabled{{opacity:.45}}
#scan{{position:fixed;inset:0;height:100dvh;background:var(--bg);display:flex;flex-direction:column;gap:12px;padding:16px 16px calc(16px + env(safe-area-inset-bottom))}}#scan .pick{{min-height:58px;flex:none}}#scan .picks .pick{{flex:1}}
header{{display:flex;align-items:center;justify-content:space-between}}header h1{{margin:0}}#view{{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;text-align:center}}#shot{{max-width:100%;max-height:100%;border-radius:10px}}[hidden]{{display:none!important}}.pick input{{position:absolute;opacity:0;width:1px;height:1px}}ul{{list-style:none;margin:0;padding:0}}</style></head>
<body><main>{send}<section><h1>{up_title}</h1><p>{up_hint}</p><div class="picks">
<label class="pick">{up_photos}<input type="file" multiple accept="image/jpeg,image/png,video/mp4,video/quicktime"></label>
<label class="pick">{up_files}<input type="file" multiple></label></div></section>
<section><h1>{scan_title}</h1><p>{scan_hint}</p><div class="picks"><button class="pick" id="begin">{scan_begin}</button></div>
<input id="cam" type="file" accept="image/jpeg" capture="environment" hidden></section><ul id="list" aria-live="polite"></ul></main>
<div id="scan" role="dialog" aria-modal="true" aria-labelledby="page" hidden><header><h1 id="page"></h1><small id="sent" aria-live="polite"></small></header>
<div id="view"><img id="shot" alt="" hidden><p id="empty">{scan_empty}</p></div>
<button class="pick" id="more"></button><div class="picks"><button class="pick done" id="retake">{scan_retake}</button><button class="pick done" id="finish">{scan_finish}</button></div></div>
<script nonce="{nonce}">
const T={words},$=i=>document.getElementById(i),list=$("list"),cam=$("cam"),queue=[];
let busy=false,photo=null,pages=T.count,sent=T.count,stuck="",ending=false;
function post(path,f,name,progress,end){{const x=new XMLHttpRequest();x.open("POST",path);x.setRequestHeader("X-File-Name",encodeURIComponent(name));
x.setRequestHeader("Content-Type","application/octet-stream");x.upload.onprogress=e=>{{if(e.lengthComputable)progress(Math.floor(e.loaded/e.total*100)+"%")}};
x.onloadend=()=>end(x.status);x.send(f)}}
function next(){{if(busy||stuck)return;if(!queue.length){{if(ending)close();return}}busy=true;const job=queue[0],[f,st]=job;
post(st?"up":"scan",f,f.name,t=>{{if(st)st.textContent=t}},code=>{{busy=false;const ok=code===201,why=code===507?T.full:T.bad;
if(st){{queue.shift();st.textContent=ok?T.ok:why;st.className=ok?"ok":"bad"}}else if(ok){{queue.shift();sent++}}else stuck=why;draw();next()}})}}
function draw(){{const n=pages+(photo?1:0)||1;$("page").textContent=T.sheet+" "+(photo||!pages?n:pages+1);$("shot").hidden=!photo;$("empty").hidden=!!photo;
$("sent").textContent=stuck||(pages?T.ok+" "+sent+"/"+pages:"");$("sent").className=stuck?"bad":"ok";
$("more").textContent=stuck?T.again:ending?"…":photo?T.next:T.take;$("more").disabled=ending&&!stuck;$("retake").disabled=!photo||ending;$("finish").disabled=ending||!photo&&!pages}}
function keep(){{if(!photo)return;queue.push([photo,null]);photo=null;pages++;URL.revokeObjectURL($("shot").src);next()}}
function close(){{busy=true;post("scan-done","","",()=>{{}},code=>{{busy=false;ending=false;if(code!==200){{stuck=T.bad;ending=true;draw();return}}
pages=sent=0;$("scan").hidden=true;const li=document.createElement("li"),t=document.createElement("span");t.textContent=T.finished;t.className="ok";li.append(t);list.append(li)}})}}
$("begin").onclick=()=>{{$("scan").hidden=false;draw();cam.click()}};
cam.onchange=()=>{{const f=cam.files[0];if(!f)return;if(photo)URL.revokeObjectURL($("shot").src);photo=f;$("shot").src=URL.createObjectURL(f);draw()}};
$("more").onclick=()=>{{if(stuck){{stuck="";draw();next();return}}keep();draw();cam.value="";cam.click()}};
$("retake").onclick=()=>{{cam.value="";cam.click()}};
$("finish").onclick=()=>{{ending=true;keep();stuck="";draw();next()}};
addEventListener("beforeunload",e=>{{if(photo||queue.length)e.preventDefault()}});
document.querySelectorAll("main .pick input").forEach(i=>i.onchange=()=>{{for(const f of i.files){{const li=document.createElement("li"),n=document.createElement("span"),st=document.createElement("small");
n.textContent=f.name;n.dir="auto";st.textContent="…";li.append(n,st);list.append(li);queue.push([f,st])}}i.value="";next()}});
</script></body></html>"""

TEXTS = {"title": "Your files", "hint": "Tap a file to save it to this phone.", "all": "Download all (ZIP)",
         "up_title": "Send to computer", "up_hint": "Keep this page open until every file says Sent.",
         "up_photos": "Photos", "up_files": "Files", "ok": "Sent", "bad": "Failed", "full": "Computer disk is full",
         "scan_title": "Scan paper", "scan_hint": "Photograph the sheets one after another. The computer straightens them into one PDF.",
         "scan_begin": "Start scanning", "scan_empty": "Take a photo of the next sheet, or finish.", "scan_retake": "Retake", "scan_finish": "Finish",
         "sheet": "Page", "next": "Done, next page", "take": "Take photo", "again": "Try again", "finished": "Check the pages on your computer."}


class PhoneShare:
    def __init__(self, on_event=None, texts=None, lang="en", receive_dir=None):
        self.on_event = on_event or (lambda kind, name: None)
        self.texts = {**TEXTS, **(texts or {})}
        self.receive_dir = receive_dir
        self.lang = lang
        self.paths, self.server, self.url = [], None, ""
        self.token = ""
        self.last_activity = 0.0
        self.active = 0
        self.scanned = 0  # a phone may reload the page after using the camera
        self._lock = threading.Lock()

    @property
    def running(self):
        return self.server is not None

    def touch(self):
        self.last_activity = time.monotonic()

    def idle_seconds(self):
        return 0 if self.active else time.monotonic() - self.last_activity

    def start(self, paths, address):
        self.stop()
        self.paths = [Path(p).resolve() for p in paths if Path(p).exists()]
        if not self.paths and not self.receive_dir:
            raise ValueError("Choose at least one file.")
        self.token = secrets.token_urlsafe(16)
        share = self

        class Handler(BaseHTTPRequestHandler):
            server_version, sys_version = "DropFlow", ""
            timeout = 60

            def do_GET(self):
                share._handle(self, True)

            def do_HEAD(self):
                share._handle(self, False)

            def do_POST(self):
                share._handle(self, True)

            def log_message(self, fmt, *args):
                pass  # request lines contain the private token

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                LOG.debug("Phone connection closed", exc_info=True)

        self.server = Server((address, 0), Handler)
        self.url = f"http://{address}:{self.server.server_address[1]}/{self.token}/"
        self.touch()
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .2},
                         name="DropFlowPhone", daemon=True).start()
        return self.url

    def stop(self):
        server, self.server = self.server, None
        if server:
            server.shutdown()
            server.server_close()
        self.url = self.token = ""

    # ----- requests ------------------------------------------------------- #
    def _headers(self, request, status, headers):
        request.send_response(status)
        for key, value in {**headers, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                           "X-Content-Type-Options": "nosniff"}.items():
            request.send_header(key, str(value))
        request.end_headers()

    def _handle(self, request, body):
        parts = unquote(urlsplit(request.path).path).split("/")
        token = self.token
        if not token or len(parts) < 3 or not hmac.compare_digest(parts[1].encode(), token.encode()):
            self._headers(request, 404, {"Content-Length": 0})
            return
        self.touch()
        with self._lock:
            self.active += 1
        try:
            if request.command == "POST":
                request.close_connection = True
                if parts[2:] == ["up"] and self.receive_dir:
                    self._receive(request, self.receive_dir)
                elif parts[2:] == ["scan"] and self.receive_dir:
                    self._receive(request, Path(self.receive_dir) / "Scan photos", time.strftime("Sheet %Y-%m-%d %H.%M.%S.jpg"), "scanned")
                elif parts[2:] == ["scan-done"] and self.receive_dir:
                    self.scanned = 0
                    self.on_event("scan_done", "")
                    self._headers(request, 200, {"Content-Length": 0})
                else:
                    self._headers(request, 404, {"Content-Length": 0})
            elif parts[2] == "":
                self._page(request, body)
            elif parts[2] == "all":
                self._zip(request, self.paths, "DropFlow.zip", body)
            elif parts[2] == "f" and len(parts) > 3 and parts[3].isdecimal() and int(parts[3]) < len(self.paths):
                path = self.paths[int(parts[3])]
                if path.is_dir():
                    self._zip(request, [path], path.name + ".zip", body)
                elif path.is_file():
                    self._file(request, path, body)
                else:
                    self._headers(request, 410, {"Content-Length": 0})
            else:
                self._headers(request, 404, {"Content-Length": 0})
        finally:
            with self._lock:
                self.active -= 1
            self.touch()

    def _page(self, request, body):
        rows = []
        for index, path in enumerate(self.paths):
            if not path.exists():
                continue
            folder = path.is_dir()
            name = path.name + (".zip" if folder else "")
            size = "ZIP" if folder else readable_size(path.stat().st_size)
            rows.append(f'<a href="f/{index}/{quote(name, safe="")}"><span dir="auto">{escape(name)}</span><small dir="ltr">{size}</small></a>')
        every = f'<a class="all" href="all"><span>{escape(self.texts["all"])}</span></a>' if len(rows) > 1 else ""
        text = {key: escape(value) for key, value in self.texts.items()}
        send = f"<section><h1>{text['title']}</h1><p>{text['hint']}</p>{every}{''.join(rows)}</section>" if rows else ""
        nonce = secrets.token_urlsafe(12)
        words = json.dumps({key: self.texts[key] for key in ("ok", "bad", "full", "sheet", "next", "take", "again", "finished")} | {"count": self.scanned}).replace("<", "\\u003c")
        data = PAGE.format(lang=self.lang, dir="rtl" if self.lang == "ar" else "ltr", send=send, nonce=nonce, words=words,
                           **{key: value for key, value in text.items() if key.startswith(("up_", "scan_"))}).encode()
        self._headers(request, 200, {"Content-Type": "text/html; charset=utf-8", "Content-Length": len(data),
                                     "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; connect-src 'self'; img-src blob:"})
        if body:
            request.wfile.write(data)
            self.on_event("opened", "")

    def _receive(self, request, folder, name="", event="received"):
        length = request.headers.get("Content-Length", "")
        if not length.isdecimal():
            self._headers(request, 411, {"Content-Length": 0})
            return
        left, folder = int(length), Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if left > shutil.disk_usage(folder).free - SPARE_DISK:
            self._headers(request, 507, {"Content-Length": 0})
            return
        name = name or safe_name(unquote(request.headers.get("X-File-Name", "")))
        partial = folder / f".{secrets.token_hex(8)}.part"
        try:
            with partial.open("xb") as stream:
                while left > 0:
                    data = request.rfile.read(min(CHUNK, left)) if self.running else b""
                    if not data:
                        raise ConnectionAbortedError("Upload stopped early")
                    stream.write(data)
                    left -= len(data)
                    self.touch()
            with self._lock:  # choose a free name and take it in one step
                target = unique_path(folder / name)
                partial.rename(target)
        finally:
            partial.unlink(missing_ok=True)
        self.scanned += event == "scanned"
        self.on_event(event, str(target))
        self._headers(request, 201, {"Content-Length": 0})

    def _file(self, request, path, body):
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            span = parse_range(request.headers.get("Range"), size)
            if span is False:
                self._headers(request, 416, {"Content-Range": f"bytes */{size}", "Content-Length": 0})
                return
            start, end = span or (0, size - 1)
            headers = {"Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                       "Content-Length": end - start + 1, "Accept-Ranges": "bytes",
                       "Content-Disposition": attachment(path.name)}
            if span:
                headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            self._headers(request, 206 if span else 200, headers)
            if not body:
                return
            stream.seek(start)
            left = end - start + 1
            while left > 0 and self.running:
                data = stream.read(min(CHUNK, left))
                if not data:
                    break
                request.wfile.write(data)
                left -= len(data)
                self.touch()
            if left == 0 and end == size - 1:
                self.on_event("sent", path.name)

    def _zip(self, request, paths, name, body):
        self._headers(request, 200, {"Content-Type": "application/zip", "Content-Disposition": attachment(name),
                                     "Connection": "close"})
        if not body:
            return
        with zipfile.ZipFile(_Unseekable(request.wfile, self.touch), "w", zipfile.ZIP_STORED, strict_timestamps=False) as archive:
            for path, inner in _zip_entries(paths):
                if not self.running:
                    raise ConnectionAbortedError("Sharing stopped")
                archive.write(path, inner)
        self.on_event("sent", name)
