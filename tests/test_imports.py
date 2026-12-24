"""Every module can be the first one imported (no hidden import order)."""
import subprocess
import sys


def test_no_circular_imports():
    code = ("import importlib, sys\n"
            "for name in ('scrapescout.healing.engine', 'scrapescout.scrapers.utils', 'scrapescout.quality.identity', 'scrapescout.prospect.engines'):\n"
            "    [sys.modules.pop(m) for m in list(sys.modules) if m == 'scrapescout' or m.startswith('scrapescout.')]\n"
            "    importlib.import_module(name)\n"
            "from scrapescout.scrapers import scrape_github\nassert callable(scrape_github)\n")
    done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
