"""Command line: `scrapescout`, `python -m scrapescout`, or `python scrapescout.py` in a checkout."""

import sys
import os

if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from scrapescout import __version__

_verbose = '--verbose' in sys.argv or '-V' in sys.argv

_args = [a for a in sys.argv[1:] if a not in ('--verbose', '-V')]
if _args:
    arg = _args[0].lower()
    if arg in ('--version', '-v', 'version'):
        print(f"ScrapeScout v{__version__}")
        sys.exit(0)
    elif arg in ('--help', '-h', 'help'):
        print(f"ScrapeScout v{__version__} - Social media lead generation tool")
        print()
        print("Usage: scrapescout [options]")
        print("       scrapescout lead <url>   Print a lead (JSON) for any profile or page")
        print('       scrapescout find "<query>" [--limit N] [--new]   Describe the leads you want')
        print("       scrapescout search-server start|stop   Free private search for `find` (needs Docker)")
        print("       scrapescout firecrawl start|stop   Read sites that need a real browser (needs Docker)")
        print("       scrapescout agentreach on|off      Read X profiles with your own login (needs Agent Reach)")
        print("       scrapescout block|unblock <who>   Do-not-contact list; `blocked` shows it")
        print("       scrapescout check [--json]   Test which platforms work from your connection")
        print()
        print("Options:")
        print("  --version, -v    Show version")
        print("  --help, -h       Show this help")
        print("  --verbose, -V    Enable debug logging (console and log file)")
        print()
        print("Run without arguments to start the interactive menu.")
        sys.exit(0)

from scrapescout import config  # noqa: E402

config.load_dotenv(config.env_path())

from scrapescout.logsetup import setup_logging  # noqa: E402

LOG_FILE = setup_logging(verbose=_verbose)

from scrapescout.cli.ui import console, show_header, show_menu, _pause, ACCENT, ACCENT_DIM  # noqa: E402
from scrapescout.cli.updates import _start_update_check, _update_cache  # noqa: E402
from scrapescout.cli.flows import (  # noqa: E402
    scrape_instagram_interactive, scrape_tiktok_interactive, scrape_linkedin_interactive,
    scrape_github_interactive, scrape_youtube_interactive, scrape_twitch_interactive,
    scrape_linktree_interactive, scrape_pinterest_interactive, scrape_from_file)
from scrapescout.cli.settings import settings_menu, view_exports  # noqa: E402
from scrapescout.cli.smart import (  # noqa: E402
    smart_scrape_interactive, _lead_json, _run_block, _run_check, _run_find, _run_firecrawl, _run_agentreach, _run_search_server, find_leads_interactive,
    lead_from_url_interactive, scraper_health_interactive)
from scrapescout.scrapers.stealth import ProxyUnavailable  # noqa: E402
from rich.markup import escape  # noqa: E402
from rich.panel import Panel  # noqa: E402
from rich.prompt import Prompt  # noqa: E402
from rich.rule import Rule  # noqa: E402


def main():
    _update_thread = _start_update_check()
    console.clear()
    _update_thread.join(timeout=3.0)
    show_header()

    latest = _update_cache.get("latest")
    if latest:
        console.print()
        console.print(Panel(
            f"[bold white]ScrapeScout v{latest} is available.[/bold white]\n"
            f"[dim]You are running v{__version__}. You can keep using it and update when it suits you.[/dim]\n\n"
            f"[{ACCENT}]pip install -U scrapescout[/{ACCENT}]  [dim]or visit[/dim]  [{ACCENT}]github.com/ayushks1ngh/ScrapeScout[/{ACCENT}]",
            border_style=ACCENT,
            title="[bold white]Update available[/bold white]",
            padding=(1, 3),
        ))
        console.print()

    while True:
        show_menu()

        try:
            choice = Prompt.ask(
                f"[{ACCENT}]>[/{ACCENT}]",
                choices=["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15"],
                default="1",
                show_choices=False
            )

            if choice == '0':
                console.clear()
                console.print()
                console.print(Rule(style=ACCENT_DIM))
                console.print(
                    f"  [bold {ACCENT}]Thanks for using ScrapeScout[/bold {ACCENT}]  "
                    "[dim]★ github.com/ayushks1ngh/ScrapeScout[/dim]"
                )
                console.print()
                break

            console.clear()

            if choice == '1':
                scrape_instagram_interactive()
            elif choice == '2':
                scrape_tiktok_interactive()
            elif choice == '3':
                scrape_linkedin_interactive()
            elif choice == '4':
                scrape_github_interactive()
            elif choice == '5':
                scrape_youtube_interactive()
            elif choice == '6':
                scrape_twitch_interactive()
            elif choice == '7':
                scrape_linktree_interactive()
            elif choice == '8':
                scrape_pinterest_interactive()
            elif choice == '9':
                scrape_from_file()
            elif choice == '10':
                view_exports()
            elif choice == '11':
                settings_menu()
            elif choice == '12':
                smart_scrape_interactive()
            elif choice == '13':
                scraper_health_interactive()
            elif choice == '14':
                lead_from_url_interactive()
            elif choice == '15':
                find_leads_interactive()

            _pause()
            console.clear()
            show_header()

        except KeyboardInterrupt:
            console.print("\n\n[yellow]Exiting...[/yellow]")
            break
        except EOFError:
            console.print("\n[yellow]No more input, exiting.[/yellow]")
            break
        except Exception as e:
            console.print(f"\n[red]✗ Error: {escape(str(e))}[/red]")


def cli():
    """Entry point."""
    try:
        _run()
    except ProxyUnavailable as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)


def _run():
    if _args and _args[0].lower() == 'lead':
        if len(_args) < 2:
            print("Usage: scrapescout lead <url>")
            sys.exit(2)
        _out, _res = _lead_json(_args[1])
        if not _out:
            print("No lead found.", file=sys.stderr)
            sys.exit(1)
        print(_out)
        sys.exit(0)
    if _args and _args[0].lower() in ('block', 'unblock', 'blocked'):
        sys.exit(0 if _run_block(_args[0].lower(), _args[1:]) else 1)
    if _args and _args[0].lower() == 'search-server':
        sys.exit(0 if _run_search_server(_args[1].lower() if len(_args) > 1 else '') else 1)
    if _args and _args[0].lower() == 'agentreach':
        sys.exit(0 if _run_agentreach(_args[1].lower() if len(_args) > 1 else '') else 1)
    if _args and _args[0].lower() == 'firecrawl':
        sys.exit(0 if _run_firecrawl(_args[1].lower() if len(_args) > 1 else '') else 1)
    if _args and _args[0].lower() == 'check':
        sys.exit(0 if _run_check(as_json='--json' in _args) else 1)
    if _args and _args[0].lower() == 'find':
        _rest = [a for a in _args[1:] if a != '--new']
        _limit = 10
        if '--limit' in _rest:
            _i = _rest.index('--limit')
            try:
                _limit = max(1, int(_rest[_i + 1]))
            except (IndexError, ValueError):
                print("--limit needs a number")
                sys.exit(2)
            del _rest[_i:_i + 2]
        if not _rest:
            print('Usage: scrapescout find "<query>" [--limit N] [--new]')
            sys.exit(2)
        sys.exit(0 if _run_find(' '.join(_rest), _limit, confirm=False, new_only='--new' in _args) else 1)
    main()


if __name__ == '__main__':
    cli()

