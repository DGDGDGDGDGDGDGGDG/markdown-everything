"""Build the browser test page into web/dist and serve it on this computer.

    python web/serve.py            build, then serve http://127.0.0.1:8765
    python web/serve.py --build    build only (the folder any static host can serve)

The Python modules are copied from the repository, so the page runs the same code as
the command. The server only hands out files; it has no way to receive one.
"""
import argparse
import functools
import http.server
import json
import shutil
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
DIST = WEB / 'dist'
PAGE = ('index.html', 'style.css', 'app.js', 'worker.js')
# The only list of what the page loads; the worker reads it from the built folder.
# tests/web_checks.py fails when one of these imports a module that is not accounted for.
MODULES = ('convert.py', 'office.py', 'sheets.py', 'docx_reader.py', 'pptx_reader.py',
           'xlsx_reader.py', 'conversion_metadata.py',
           'flagcodes.py', 'picture_text.py', 'positions.py', 'code_listing.py', 'overlines.py', 'folder_trees.py')
CDN = 'https://cdn.jsdelivr.net'
# The worker gets its rules from its own response, not from the page's <meta> tag.
# It may fetch only this server and the Pyodide files, so it cannot send a file elsewhere.
WORKER_POLICY = (f"default-src 'none'; script-src 'self' {CDN} 'wasm-unsafe-eval'; "
                 f"connect-src 'self' {CDN}")


def build():
    shutil.rmtree(DIST, ignore_errors=True)
    (DIST / 'py').mkdir(parents=True)
    for name in PAGE:
        shutil.copy2(WEB / name, DIST / name)
    for name in MODULES:
        shutil.copy2(ROOT / name, DIST / 'py' / name)
    shutil.copy2(WEB / 'web_convert.py', DIST / 'py' / 'web_convert.py')
    names = [*MODULES, 'web_convert.py']
    (DIST / 'py' / 'modules.json').write_text(json.dumps(names), encoding='utf-8')
    return DIST


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      '.js': 'text/javascript', '.py': 'text/x-python'}

    def end_headers(self):
        if self.path.split('?')[0] == '/worker.js':
            self.send_header('Content-Security-Policy', WORKER_POLICY)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build and serve the browser test page.')
    parser.add_argument('--build', action='store_true', help='build web/dist and stop')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    folder = build()
    if args.build:
        print(f'Built {folder}')
        return
    handler = functools.partial(Handler, directory=str(folder))
    with http.server.ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        print(f'Serving http://127.0.0.1:{args.port} (Ctrl+C to stop)', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
