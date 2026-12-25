"""Console, theme, banner, menu and shared display helpers."""

import sys

from scrapescout import __version__, config
from scrapescout.scrapers.stealth import proxy_status
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.table import Table
from rich import box
from rich.text import Text
from rich.theme import Theme
from rich.rule import Rule

VERBOSE = '--verbose' in sys.argv or '-V' in sys.argv

ACCENT = "#a70947"
ACCENT_DIM = "#6b0530"
ACCENT_LIGHT = "#d64d7a"
ACCENT_MUTED = "#4a0727"

_GRAD_START = (255, 107, 157)
_GRAD_END = (167, 9, 71)

_GLYPHS = {
    'O': ("█████", "█   █", "█   █", "█   █", "█████"),
    'P': ("█████", "█   █", "█████", "█    ", "█    "),
    'E': ("█████", "█    ", "████ ", "█    ", "█████"),
    'S': ("█████", "█    ", "█████", "    █", "█████"),
    'C': ("█████", "█    ", "█    ", "█    ", "█████"),
    'R': ("█████", "█   █", "█████", "█  █ ", "█   █"),
    'T': ("█████", "  █  ", "  █  ", "  █  ", "  █  "),
    'U': ("█   █", "█   █", "█   █", "█   █", "█████"),
    'A': ("█████", "█   █", "█████", "█   █", "█   █"),
}


def _render_logo(word: str):
    """Block-letter banner lines for word, one string per row."""
    return [" ".join(_GLYPHS[ch][row] for ch in word) for row in range(5)]


_LOGO_LINES = _render_logo("SCRAPESCOUT")

_session_stats = {"scraped": 0}

custom_theme = Theme({
    "prompt.choices": ACCENT,
    "prompt.default": "dim",
})
console = Console(theme=custom_theme)
Prompt.prompt_suffix = " "
Confirm.prompt_suffix = " "


def _update_env(name, value):
    config.update_env_file(config.env_path(), name, value)


def _platform_header(name: str, subtitle: str = "No login required"):
    """Print a consistent platform header."""
    console.print()
    console.print(Rule(
        f"[bold white]{name}[/bold white]  [dim]{subtitle}[/dim]",
        style=ACCENT_DIM,
        align="left"
    ))
    console.print()


def _profile_card(profile: dict):
    """Display a scraped profile as a compact card."""
    _session_stats["scraped"] += 1
    lines = []

    if profile.get('full_name'):
        lines.append(f"[bold white]{escape(profile['full_name'][:50])}[/bold white]")

    stats = []
    if profile.get('follower_count'):
        stats.append(f"[white]{profile['follower_count']:,}[/white] [dim]followers[/dim]")
    if profile.get('following_count'):
        stats.append(f"[white]{profile['following_count']:,}[/white] [dim]following[/dim]")
    if stats:
        lines.append("  ·  ".join(stats))

    email = profile.get('email', '')
    if profile.get('bio'):
        bio = profile['bio'].replace('\n', ' ')
        if email:
            bio = bio.replace(email, '').strip(' |·-,')
        bio = bio[:80] + '...' if len(bio) > 80 else bio
        if bio:
            lines.append(f"[dim]{escape(bio)}[/dim]")

    if email:
        lines.append(f"[bold {ACCENT}]{escape(email)}[/bold {ACCENT}]")

    if profile.get('website'):
        lines.append(f"[dim]{escape(profile['website'])}[/dim]")

    if profile.get('phone'):
        lines.append(f"[dim]{escape(str(profile['phone']))}[/dim]")

    username = profile.get('username', '?')
    console.print(Panel(
        "\n".join(lines) if lines else "[dim]No data[/dim]",
        title=f"[bold white]@{escape(username)}[/bold white]",
        title_align="left",
        border_style=ACCENT_DIM,
        box=box.ROUNDED,
        padding=(0, 2),
        width=64
    ))


def _success_summary(successful: int, total: int, item_type: str = "profiles"):
    """Print a compact success summary line."""
    console.print()
    if successful == total:
        console.print(f"  [green]OK[/green] [white]{successful}/{total} {item_type} scraped[/white]")
    elif successful > 0:
        console.print(f"  [yellow]DONE[/yellow] [white]{successful}/{total} {item_type} scraped[/white]")
    else:
        console.print(f"  [red]FAIL[/red] [white]0/{total} {item_type} scraped[/white]")
    console.print()


def _export_result(filename: str, count: int, item_type: str = "profiles"):
    """Print a compact export confirmation line."""
    console.print(f"  [green]Saved[/green] [white]{filename}[/white] [dim]({count} {item_type})[/dim]")
    console.print()


def _no_results():
    """Print no-results feedback."""
    console.print()
    console.print("  [yellow]No profiles were scraped successfully[/yellow]")
    console.print()


def _pause():
    """Pause before returning to menu so the user can review output."""
    console.print()
    console.print(Rule(style=ACCENT_MUTED))
    Prompt.ask("[dim]Press Enter to continue[/dim]", default="")


def _gradient_line(text: str, row: int, total_rows: int) -> Text:
    """Apply a per-character color gradient across a line of text.
    Row position shifts the gradient vertically (top rows lighter, bottom darker)."""
    t = Text()
    length = len(text.rstrip())
    row_shift = row / max(total_rows - 1, 1)

    for j, char in enumerate(text):
        if j < length and char != ' ':
            h_progress = j / max(length - 1, 1)
            progress = h_progress * 0.6 + row_shift * 0.4
            progress = max(0.0, min(1.0, progress))

            r = int(_GRAD_START[0] + (_GRAD_END[0] - _GRAD_START[0]) * progress)
            g = int(_GRAD_START[1] + (_GRAD_END[1] - _GRAD_START[1]) * progress)
            b = int(_GRAD_START[2] + (_GRAD_END[2] - _GRAD_START[2]) * progress)
            t.append(char, style=f"bold #{r:02x}{g:02x}{b:02x}")
        else:
            t.append(char)
    return t


def _gradient_bar() -> Text:
    """Create a thin gradient bar spanning the terminal width."""
    width = min(console.width, 80)
    t = Text()
    for j in range(width):
        progress = j / max(width - 1, 1)
        r = int(_GRAD_START[0] + (_GRAD_END[0] - _GRAD_START[0]) * progress)
        g = int(_GRAD_START[1] + (_GRAD_END[1] - _GRAD_START[1]) * progress)
        b = int(_GRAD_START[2] + (_GRAD_END[2] - _GRAD_START[2]) * progress)
        t.append("▀", style=f"#{r:02x}{g:02x}{b:02x}")
    return t


def show_header():
    console.print()
    console.print(_gradient_bar(), justify="center")
    console.print()

    total = len(_LOGO_LINES)
    for i, line in enumerate(_LOGO_LINES):
        t = _gradient_line(line, i, total)
        console.print(t, justify="center")

    console.print()
    console.print(f"[dim]v{__version__}[/dim]  [white]Lead Generation Tool[/white]", justify="center", highlight=False)

    console.print()
    console.print(_gradient_bar(), justify="center")

    ps = proxy_status()
    if ps == 'custom':
        proxy_str = "[green]● custom[/green]"
    elif ps == 'file':
        proxy_str = "[green]● rotating[/green]"
    elif ps == 'free':
        proxy_str = "[yellow]● free[/yellow]"
    else:
        proxy_str = "[dim]○ off[/dim]"

    status = f"[dim]github.com/ayushks1ngh/ScrapeScout[/dim]  ·  [dim]Proxy:[/dim] {proxy_str}"
    if _session_stats["scraped"] > 0:
        status += f"  ·  [dim]Scraped:[/dim] [white]{_session_stats['scraped']}[/white]"
    console.print(status, justify="center")
    console.print()


_PLATFORM_ITEMS = [
    ("1", "Instagram", "profiles"), ("2", "TikTok", "profiles"), ("3", "LinkedIn", "cookie"),
    ("4", "GitHub", "profiles"), ("5", "YouTube", "channels"), ("6", "Twitch", "streamers"),
    ("7", "Linktree", "link-in-bio"), ("8", "Pinterest", "profiles"),
]
_TOOL_ITEMS = [
    ("9", "Bulk Scrape", "from file"), ("10", "Exports", "view files"),
    ("11", "Settings", "config"), ("12", "Smart Scrape", "any URL (AI)"),
    ("13", "Scraper Health", "self-healing"), ("14", "Lead from URL", "any page"),
    ("15", "Find Leads", "describe them"), ("0", "Exit", ""),
]


def _menu_cell(item) -> str:
    n, name, desc = item
    return f"  [{ACCENT}]{('[' + n + ']'):<4}[/{ACCENT}] [bold white]{name}[/bold white]  [dim]{desc}[/dim]"


def _menu_grid(items) -> Table:
    """Two columns, filled top to bottom, so numbers read down the left side first."""
    half = (len(items) + 1) // 2
    grid = Table(show_header=False, box=None, padding=(0, 0), pad_edge=False, expand=False)
    grid.add_column("", width=42)
    grid.add_column("", width=42)
    for i in range(half):
        right = items[half + i] if half + i < len(items) else None
        grid.add_row(_menu_cell(items[i]), _menu_cell(right) if right else "")
    return grid


def show_menu():
    console.print(Rule("[bold white]Platforms[/bold white]", style=ACCENT_DIM, align="left"))
    console.print()
    console.print(_menu_grid(_PLATFORM_ITEMS))
    console.print()
    console.print(Rule("[bold white]Tools[/bold white]", style=ACCENT_DIM, align="left"))
    console.print()
    console.print(_menu_grid(_TOOL_ITEMS))
    console.print()


