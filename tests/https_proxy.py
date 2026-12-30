# kleiner HTTPS-Reverse-Proxy: 8443 -> 8095
import http.server,http.client,ssl
class H(http.server.BaseHTTPRequestHandler):
    def do(s):
        b=s.rfile.read(int(s.headers.get('Content-Length',0) or 0)); k=http.client.HTTPConnection('127.0.0.1',8095,timeout=30)
        h={a:v for a,v in s.headers.items()}; h['X-Forwarded-For']=s.client_address[0]; h['Connection']='close'
        k.request(s.command,s.path,b or None,h); r=k.getresponse(); d=r.read(); s.send_response(r.status)
        for a,v in r.getheaders(): s.send_header(a,v)
        s.end_headers(); s.wfile.write(d)
    do_GET=do_POST=do_OPTIONS=do
    def log_message(s,*a): pass
v=http.server.ThreadingHTTPServer(('127.0.0.1',8443),H); c=ssl.create_default_context(ssl.Purpose.CLIENT_AUTH); import sys; c.load_cert_chain(*sys.argv[1:]); v.socket=c.wrap_socket(v.socket,server_side=True); v.serve_forever()
