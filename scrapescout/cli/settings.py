"""Settings screen and export browser."""

import os
import time
from pathlib import Path

from scrapescout import config
from rich.markup import escape
from rich.prompt import Prompt, Confirm
from rich.table import Table
from rich import box
from rich.rule import Rule
from scrapescout.cli.ui import (ACCENT, ACCENT_DIM, console, _session_stats, _update_env, _platform_header)
from scrapescout.scrapers.stealth import proxy_status

def settings_menu():
    _platform_header("Settings", "Configure ScrapeScout")

    ps = proxy_status()
    current_proxy = config.env('PROXY')
    free_enabled = config.flag('FREE_PROXY')
    proxy_file = config.env('PROXY_FILE')
    delay_min = config.env('DELAY_MIN', '1.0')
    delay_max = config.env('DELAY_MAX', '2.5')
    li_cookie = config.linkedin_cookie()

    proxy_str = f"[green]{ps}[/green]" if ps != 'none' else "[red]off[/red]"
    if current_proxy:
        proxy_str += f"  [dim]{current_proxy[:40]}[/dim]"
    elif proxy_file:
        proxy_str += f"  [dim]{proxy_file[:40]}[/dim]"

    console.print(f"  [dim]Proxy:[/dim]     {proxy_str}")
    console.print(f"  [dim]Free proxy:[/dim] [green]on[/green]" if free_enabled else f"  [dim]Free proxy:[/dim] [dim]off[/dim]")
    console.print(f"  [dim]Delay:[/dim]     [white]{delay_min}s - {delay_max}s[/white]")
    console.print(f"  [dim]LinkedIn:[/dim]  [green]cookie set[/green]" if li_cookie else f"  [dim]LinkedIn:[/dim]  [dim]not configured[/dim]")
    console.print(f"  [dim]Scraped:[/dim]   [white]{_session_stats['scraped']}[/white] [dim]this session[/dim]")
    console.print()

    console.print(Rule("[bold white]Proxy[/bold white]", style=ACCENT_DIM, align="left"))
    console.print()
    console.print(f"  [{ACCENT}][1][/{ACCENT}]  Set proxy URL")
    console.print(f"  [{ACCENT}][2][/{ACCENT}]  Set proxy file")
    console.print(f"  [{ACCENT}][3][/{ACCENT}]  Toggle free proxy")
    console.print(f"  [{ACCENT}][4][/{ACCENT}]  Test connection")
    console.print(f"  [{ACCENT}][5][/{ACCENT}]  Remove proxy")
    console.print()

    console.print(Rule("[bold white]Scraping[/bold white]", style=ACCENT_DIM, align="left"))
    console.print()
    console.print(f"  [{ACCENT}][6][/{ACCENT}]  Set scrape delay")
    console.print(f"  [{ACCENT}][7][/{ACCENT}]  Set LinkedIn cookie")
    console.print(f"  [{ACCENT}][9][/{ACCENT}]  Set Brave Search API key (for Find Leads)")
    console.print()

    console.print(Rule("[bold white]Data[/bold white]", style=ACCENT_DIM, align="left"))
    console.print()
    console.print(f"  [{ACCENT}][8][/{ACCENT}]  Clear all exports")
    console.print(f"  [{ACCENT}][0][/{ACCENT}]  Back to menu")
    console.print()

    choice = Prompt.ask(f"[{ACCENT}]>[/{ACCENT}]", choices=["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"], default="0")

    import httpx as _httpx

    if choice == '1':
        url = Prompt.ask("[>] Proxy URL (e.g. http://user:pass@host:port)")
        if url.strip():
            _update_env('PROXY', url.strip())
            console.print(f"[green]✓ Proxy set[/green]")

    elif choice == '2':
        filepath = Prompt.ask("[>] Path to proxy list file")
        if filepath.strip():
            if os.path.exists(filepath.strip()):
                _update_env('PROXY_FILE', filepath.strip())
                console.print(f"[green]✓ Proxy file set[/green]")
            else:
                console.print(f"[red]✗ File not found: {filepath.strip()}[/red]")

    elif choice == '3':
        if free_enabled:
            _update_env('FREE_PROXY', 'false')
            console.print("[yellow]✓ Free proxy disabled[/yellow]")
        else:
            _update_env('FREE_PROXY', 'true')
            console.print("[green]✓ Free proxy enabled[/green]")

    elif choice == '4':
        console.print("[white]Testing connection...[/white]")
        from scrapescout.scrapers.stealth import ProxyUnavailable, get_proxy
        try:
            px = get_proxy()
        except ProxyUnavailable as e:
            console.print(f"[red]✗ {escape(str(e))}[/red]")
            return
        if not px:
            console.print("[dim]No proxy configured, testing direct...[/dim]")
            try:
                resp = _httpx.get('https://httpbin.org/ip', timeout=10)
                ip = resp.json().get('origin', '?')
                console.print(f"[green]✓ Direct connection works. IP: {ip}[/green]")
            except Exception as e:
                console.print(f"[red]✗ Connection failed: {str(e)[:80]}[/red]")
        else:
            console.print(f"[dim]Trying: {px[:60]}[/dim]")
            proxy_url = px if px.startswith('http') else f'http://{px}'
            try:
                resp = _httpx.get('https://httpbin.org/ip', proxy=proxy_url, timeout=10, verify=False)
                ip = resp.json().get('origin', '?')
                console.print(f"[green]✓ Proxy works! IP: {ip}[/green]")
            except Exception as e:
                console.print(f"[red]✗ Proxy failed: {str(e)[:80]}[/red]")
                if free_enabled:
                    console.print("[yellow]Free proxies are unreliable. Trying others...[/yellow]")
                    from scrapescout.scrapers.stealth import _fetch_free_proxies
                    proxies = _fetch_free_proxies()
                    for p in proxies[:3]:
                        p_url = p if p.startswith('http') else f'http://{p}'
                        console.print(f"[dim]Trying: {p_url[:60]}[/dim]")
                        try:
                            resp = _httpx.get('https://httpbin.org/ip', proxy=p_url, timeout=8, verify=False)
                            ip = resp.json().get('origin', '?')
                            console.print(f"[green]✓ Found working proxy! IP: {ip}[/green]")
                            break
                        except Exception:
                            console.print(f"[red]✗ Dead[/red]")
                    else:
                        console.print("[red]All free proxies failed. Use a paid proxy.[/red]")

    elif choice == '5':
        _update_env('PROXY', '')
        _update_env('FREE_PROXY', 'false')
        _update_env('PROXY_FILE', '')
        console.print("[yellow]✓ Proxy removed[/yellow]")

    elif choice == '6':
        console.print(f"[dim]Current: {delay_min}s - {delay_max}s between requests[/dim]")
        new_min = Prompt.ask("[>] Min delay (seconds)", default=delay_min)
        new_max = Prompt.ask("[>] Max delay (seconds)", default=delay_max)
        try:
            fmin, fmax = float(new_min), float(new_max)
            if fmin < 0 or fmax < fmin:
                console.print("[red]✗ Invalid range[/red]")
            else:
                _update_env('DELAY_MIN', str(fmin))
                _update_env('DELAY_MAX', str(fmax))
                console.print(f"[green]✓ Delay set to {fmin}s - {fmax}s[/green]")
        except ValueError:
            console.print("[red]✗ Must be numbers[/red]")

    elif choice == '7':
        console.print("[white]Paste your LinkedIn li_at cookie value:[/white]")
        console.print("[dim]Chrome > F12 > Application > Cookies > linkedin.com > li_at[/dim]")
        cookie = Prompt.ask("[>] li_at", default="")
        if cookie.strip():
            _update_env('LINKEDIN_COOKIE', cookie.strip())
            console.print("[green]✓ LinkedIn cookie saved[/green]")

    elif choice == '9':
        console.print("[dim]Get a key at https://brave.com/search/api/ (check their current free allowance).[/dim]")
        key = Prompt.ask("[>] Brave Search API key", default="", password=True)
        if key.strip():
            _update_env('BRAVE_KEY', key.strip())
            console.print("[green]✓ Find Leads will use Brave Search[/green]")

    elif choice == '8':
        csv_files = list(Path('.').glob('*_export_*.csv'))
        if not csv_files:
            console.print("[yellow]No exports to clear[/yellow]")
        else:
            console.print(f"[yellow]This will delete {len(csv_files)} export file(s)[/yellow]")
            if Confirm.ask("[>] Continue?", default=False):
                for f in csv_files:
                    f.unlink()
                console.print(f"[green]✓ Deleted {len(csv_files)} exports[/green]")



def view_exports():
    _platform_header("Exports", "Your scraped data")

    csv_files = list(Path('.').glob('*_export_*.csv'))

    if not csv_files:
        console.print("  [yellow]No exports found yet[/yellow]")
        console.print("  [dim]Run a scrape to create your first export[/dim]")
        return

    csv_files.sort(key=lambda x: x.stat().st_mtime, reverse=True)

    table = Table(box=box.MINIMAL_HEAVY_HEAD, border_style="dim", padding=(0, 1))
    table.add_column("#", style="dim", width=4)
    table.add_column("Filename", style="white")
    table.add_column("Size", style="white", justify="right")
    table.add_column("Date", style="dim")

    for i, file in enumerate(csv_files[:10], 1):
        size = file.stat().st_size / 1024
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(file.stat().st_mtime))
        table.add_row(str(i), file.name, f"{size:.1f} KB", mtime)

    console.print(table)
    console.print(f"  [dim]{len(csv_files)} exports total[/dim]")
    console.print()


