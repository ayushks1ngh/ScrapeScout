"""Smart scrape, find, any-URL lead and health report flows."""


from rich.markup import escape
from rich.prompt import Prompt, Confirm
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from app.cli.ui import (ACCENT, console, _platform_header)

def smart_scrape_interactive():
    """Scrape any URL: Scrapling fetches it, the configured LLM extracts the data."""
    from app.scrapers.ai import ai_enabled, ai_extract, llm_name, CONTACT_PROMPT
    from app.scrapers.fetch import engine_mode

    _platform_header("Smart Scrape", f"engine: {engine_mode()}  |  LLM: {llm_name() or 'off'}")
    if not ai_enabled():
        console.print("[yellow]No LLM configured.[/yellow] Set [bold]SCRAPESCOUT_LLM[/bold] in .env, e.g.")
        console.print("  [dim]SCRAPESCOUT_LLM=ollama/llama3.2[/dim]  (local, free)")
        console.print("  [dim]SCRAPESCOUT_LLM=openai/gpt-4o-mini[/dim] + [dim]SCRAPESCOUT_LLM_KEY=...[/dim]")
        return

    url = Prompt.ask(f"[{ACCENT}]URL[/{ACCENT}]").strip()
    if not url:
        return
    prompt = Prompt.ask(f"[{ACCENT}]What to extract[/{ACCENT}]", default="contact details")
    prompt = CONTACT_PROMPT if prompt == "contact details" else prompt

    with console.status("Fetching and extracting..."):
        result = ai_extract(url, prompt)
    if not result:
        console.print("[red]✗ Nothing extracted (blocked page, LLM unreachable, or empty result).[/red]")
        return
    import json
    console.print(json.dumps(result, indent=2, ensure_ascii=False), markup=False)


def _lead_json(url: str):
    import json
    from app.lead.any_url import lead_from_url
    res = lead_from_url(url)
    if not res.lead:
        return None, res
    return json.dumps(res.lead, indent=2, ensure_ascii=False), res


def _show_plan(plan):
    rng = ""
    if plan.min_followers is not None or plan.max_followers is not None:
        lo = f"{plan.min_followers:,}" if plan.min_followers is not None else "0"
        hi = f"{plan.max_followers:,}" if plan.max_followers is not None else "any"
        rng = f"{lo} to {hi}"
    console.print(f"  [dim]looking for[/dim]  {escape(plan.terms or '(anything)')}")
    console.print(f"  [dim]location   [/dim]  {escape(plan.location or 'any')}")
    console.print(f"  [dim]platforms  [/dim]  {', '.join(plan.platforms)}")
    console.print(f"  [dim]followers  [/dim]  {rng or 'any'}")
    for note in plan.notes:
        console.print(f"  [yellow]note[/yellow]         {escape(note)}")
    console.print()


def _run_find(query: str, limit: int, confirm: bool = True):
    from app.prospect.pipeline import export_csv, run
    from app.prospect.query import parse_query

    plan = parse_query(query)
    if not plan.terms and not plan.location:
        console.print("[red]✗ Describe who you want, e.g. \"yoga studio owners in Austin with 5k+ followers\".[/red]")
        return None
    _show_plan(plan)
    if confirm and not Confirm.ask(f"[{ACCENT}]Search with this plan?[/{ACCENT}]", default=True):
        return None

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(),
                  console=console, transient=True) as prog:
        task = prog.add_task("Finding profiles...", total=None)

        def on_progress(stage, i, n):
            prog.update(task, description="Scraping and enriching..." if stage == 'scraping' else
                        "Found candidates", total=n, completed=i)

        out = run(plan, per_platform=limit, on_progress=on_progress)

    leads, st = out['leads'], out['stats']
    console.print(f"[dim]{st['discovered']} found · {st['scraped']} scraped · {st['filtered_out']} outside "
                  f"follower range · {st['merged']} duplicates merged · {st['failed']} failed[/dim]")
    problems = out['search_problems']
    for platform, why in problems.items():
        console.print(f"[yellow]! {platform}: {escape(why)}[/yellow]")
    if not leads:
        if problems:
            console.print("[yellow]No leads, because the search did not work.[/yellow]")
            console.print("[dim]For dependable searches, add a Brave Search API key in Settings, or point "
                          "SCRAPESCOUT_SEARXNG_URL at your own SearXNG server.[/dim]")
        elif not st['discovered']:
            console.print("[yellow]The search worked but found no profiles. Try a looser query.[/yellow]")
        else:
            console.print("[yellow]Profiles were found, but none could be scraped within your limits.[/yellow]")
        return None
    table = Table(box=None, padding=(0, 2), pad_edge=False)
    for col in ("Score", "Platforms", "Name", "Followers", "Email"):
        table.add_column(col)
    for l in leads[:15]:
        table.add_row(str(l.get('quality_score', l.get('lead_score', 0))),
                      ', '.join(l.get('platforms') or [l.get('platform', '')]),
                      escape((l.get('full_name') or l.get('username') or '')[:28]),
                      f"{l.get('total_reach', l.get('follower_count', 0)):,}" + ("?" if l.get('followers_unknown') else ""),
                      escape(l.get('email') or "-"))
    console.print(table)
    console.print("[dim]Score reasons are in the score_explain column of the CSV.[/dim]")
    path = export_csv(leads)
    console.print(f"\n[{ACCENT}]✓[/{ACCENT}] {len(leads)} leads saved to [bold]{path}[/bold]")
    return path


def find_leads_interactive():
    """Describe the leads you want in plain English."""
    _platform_header("Find Leads", "e.g. yoga studio owners in Austin with 5k+ followers on instagram")
    query = Prompt.ask(f"[{ACCENT}]Who are you looking for?[/{ACCENT}]").strip()
    if query:
        _run_find(query, limit=10)


def lead_from_url_interactive():
    """Paste any profile or page URL and get a normalized lead."""
    _platform_header("Lead from URL", "profile links use the platform scraper, other pages use generic extraction")
    url = Prompt.ask(f"[{ACCENT}]URL[/{ACCENT}]").strip()
    if not url:
        return
    with console.status("Fetching..."):
        out, res = _lead_json(url)
    if not out:
        console.print("[red]✗ No lead found (blocked page, nothing person-like on it, or not found).[/red]")
        return
    console.print(f"[dim]source: {res.source}  |  tier: {res.tier}[/dim]")
    console.print(out, markup=False)


def scraper_health_interactive():
    """Which extraction tier served each platform recently, and what has been learned."""
    from app.healing.engine import get_cache
    from app.healing.report import summarize

    _platform_header("Scraper Health", "last 7 days")
    cache = get_cache()
    rows = summarize(cache.stats())
    if not rows:
        console.print("[dim]No runs recorded yet. Scrape something first.[/dim]")
        return

    colors = {'healthy': 'green', 'healing': 'yellow', 'broken': 'red', 'idle': 'dim'}
    table = Table(box=None, padding=(0, 2), pad_edge=False)
    for col in ("Platform", "Status", "Runs", "Own parser", "Healed", "Failed", "Learned selectors"):
        table.add_column(col)
    for r in rows:
        learned = len(cache.selectors(r['platform']))
        table.add_row(r['platform'], f"[{colors[r['status']]}]{r['status']}[/{colors[r['status']]}]",
                      str(r['total']), f"{r['primary_rate']}%", str(r['healed']), str(r['failed']), str(learned))
    console.print(table)
    console.print()
    console.print("[dim]healing = own parser failing, backup tiers serving leads. "
                  "broken = nothing worked. Set SCRAPESCOUT_LLM to let the LLM tier repair broken platforms.[/dim]")



def _run_check(as_json: bool = False) -> bool:
    """Try every platform once. True when nothing failed."""
    from app import livecheck
    if as_json:
        import json
        checks = livecheck.run()
        print(json.dumps(livecheck.as_json(checks), indent=2, ensure_ascii=False))
    else:
        with console.status("Reading one well-known public account per platform..."):
            checks = livecheck.run()
        colors = {'working': 'green', 'incomplete': 'yellow', 'failed': 'red'}
        table = Table(box=None, padding=(0, 2), pad_edge=False)
        for col in ("Source", "Status", "Time", "Detail"):
            table.add_column(col)
        for c in checks:
            table.add_row(c.name, f"[{colors[c.status]}]{c.status}[/{colors[c.status]}]", f"{c.seconds:.1f}s", escape(c.detail))
        console.print(table)
        console.print("[dim]LinkedIn is not tested because it needs your own login cookie.[/dim]")
    return all(c.status != 'failed' for c in checks)
