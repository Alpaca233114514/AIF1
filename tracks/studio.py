"""Loopback-only UI for workshop.py."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import webbrowser

from game import ROOT, IDS
from workshop import DB, FIELDS, PRESETS, request

FILES = {"/": ROOT/"studio"/"index.html", **{"/"+name: ROOT/"studio"/name
         for name in ("app.js","model.js","style.css")}}
for name in ("04-gemini.glb", "06-gpt.glb", "03-claude.glb"):
    FILES["/"+name] = ROOT.parent/"models"/name
for name in ("build/three.module.js", "build/three.core.js", "examples/jsm/controls/OrbitControls.js",
             "examples/jsm/environments/RoomEnvironment.js","examples/jsm/loaders/GLTFLoader.js",
             "examples/jsm/utils/BufferGeometryUtils.js"):
    FILES["/three/"+name] = ROOT.parent/"node_modules"/"three"/name
MIME = {".js":"text/javascript", ".html":"text/html; charset=utf-8", ".css":"text/css",
        ".glb":"model/gltf-binary"}


def tracks():
    out = {}
    for key in IDS:
        t = json.loads((ROOT/(key+".json")).read_text("utf-8"))
        out[key] = dict(name=t["cn"], length=t["length"], turns=len(t["turns"]),
                        points=[[round(r[1]),round(r[3])] for r in t["samples"][::5]])
    return out


def server(port=0, db=DB):
    catalog = dict(fields=FIELDS, presets=PRESETS, tracks=tracks())

    class Handler(BaseHTTPRequestHandler):
        def reply(self, obj, status=200, mime="application/json"):
            data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            if self.path == "/catalog":
                return self.reply(catalog)
            file = FILES.get(self.path)
            if not file or not file.is_file():
                return self.send_error(404)
            self.reply(file.read_bytes(), mime=MIME[file.suffix])

        def do_POST(self):
            if (self.path != "/workshop" or self.headers.get("Host") != host or
                    self.headers.get("Origin") != "http://"+host or
                    self.headers.get("Content-Type") != "application/json"):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 16384:
                    raise ValueError("请求大小无效")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict) or (data.get("action") != "preview"
                                                and type(data.get("revision")) is not int):
                    raise ValueError("无效请求")
                answer = request(data["team"], data["action"], data.get("design"),
                                 data.get("track",IDS[0]), data.get("revision"), db, data.get("reserve",0))
            except (KeyError, TypeError, ValueError, RecursionError) as exc:
                return self.reply(dict(error=str(exc)),400)
            self.reply(answer)

    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{http.server_port}"
    return http


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--db",type=Path,default=DB)
    args = parser.parse_args()
    if not FILES["/three/build/three.module.js"].is_file():
        parser.error("缺少 Three.js，请在源码根目录运行 npm ci --ignore-scripts")
    if any(not file.is_file() for file in FILES.values() if file.suffix == ".glb"):
        parser.error("缺少车模，请在源码根目录运行 npm run build:cars")
    with server(args.port, args.db) as http:
        url = f"http://127.0.0.1:{http.server_port}/"
        print(url,flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
