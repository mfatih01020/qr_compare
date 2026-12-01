import http.server
import socketserver
import time
import sys
import os

BLOCKED_EXTS = ('.db', '.sqlite', '.sqlite3', '.log', '.env', '.key', '.jks', '.py', '.bat', '.ps1')
BLOCKED_FILES = ('.flask_secret', '.master_key', '.session_token', 'app.log', 'supervisor.log', 'cikis_kayitlari.db')

class RestrictedShareHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        sys.stdout.write(f"{self.address_string()} - {format%args}\n")
        sys.stdout.flush()

    def translate_path(self, path):
        # Güvenlik Kontrolü: Gizli dosya ve veritabanlarına erişimi engelle
        clean_path = super().translate_path(path)
        base = os.path.basename(clean_path).lower()
        if base in BLOCKED_FILES or any(base.endswith(ext) for ext in BLOCKED_EXTS) or '/.' in path:
            self.send_error(403, "Bu dosyaya erisim guvenlik nedeniyle engellenmistir.")
            return None
        return clean_path

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except Exception as e:
            sys.stderr.write(f"Veri aktarim bildirimi: {e}\n")

class RobustServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

def main():
    host = os.environ.get("SHARE_HOST", "127.0.0.1")
    port = int(os.environ.get("SHARE_PORT", "8000"))
    while True:
        try:
            with RobustServer((host, port), RestrictedShareHandler) as httpd:
                print(f"Guvenli paylasim sunucusu ({host}:{port}) calisiyor...", flush=True)
                httpd.serve_forever()
        except Exception as e:
            sys.stderr.write(f"Sunucu hatasi, yeniden deneniyor: {e}\n")
            time.sleep(1)

if __name__ == '__main__':
    main()
