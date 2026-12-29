"""Single-operator, loopback-only studio with no access to the CareerOS database."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from . import profiles, studio


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,data,code=200):
        html=isinstance(data,bytes)
        body=data if html else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        port=self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}",f"localhost:{port}")

    def do_GET(self):
        if not self.allowed():return self.reply({},403)
        path=urlsplit(self.path).path
        if path in ("/","/studio","/studio/"):return self.reply(studio.page(standalone=True))
        if path=="/studio/profile":return self.reply(profiles.blank())
        if path=="/studio/example":return self.reply(profiles.example())
        self.reply({},404)

    def do_POST(self):
        if (not self.allowed() or self.path!="/studio/run" or
            self.headers.get("Origin")!="http://"+self.headers["Host"] or
            self.headers.get_content_type()!="application/json"):
            return self.reply({},403)
        studio.serve(self)


if __name__=="__main__":
    print("Open http://127.0.0.1:8769/studio in a browser. Press Ctrl+C to stop.",flush=True)
    server=ThreadingHTTPServer(("127.0.0.1",8769),Handler)
    import sys
    if "--open" in sys.argv:
        import webbrowser
        webbrowser.open("http://127.0.0.1:8769/studio")
    server.serve_forever()
