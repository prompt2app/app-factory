# Loaded by every Python in a 零代码 run (PYTHONPATH=scripts/pyua): gives urllib a User-Agent of its own.
# Cloudflare's edge answers 403 to the default "Python-urllib/x.y" in front of the 敲敲云 proxy (workers.dev),
# while requests / curl pass; several 敲敲云 skill scripts use urllib.
import urllib.request as _r

_orig_init = _r.OpenerDirector.__init__


def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    self.addheaders = [("User-agent", "p2a-nocode/1.0")]


_r.OpenerDirector.__init__ = _init
