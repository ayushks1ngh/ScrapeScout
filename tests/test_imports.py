"""Every module can be the first one imported (no hidden import order)."""
import subprocess
import sys


def test_no_circular_imports():
    code = ("import importlib, sys\n"
            "for name in ('app.healing.engine', 'app.scrapers.utils', 'app.quality.identity', 'app.prospect.engines'):\n"
            "    [sys.modules.pop(m) for m in list(sys.modules) if m == 'app' or m.startswith('app.')]\n"
            "    importlib.import_module(name)\n"
            "from app.scrapers import scrape_github\nassert callable(scrape_github)\n")
    done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
