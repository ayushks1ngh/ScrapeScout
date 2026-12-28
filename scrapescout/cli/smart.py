"""Smart scrape, find, any-URL lead and health report flows."""


from rich.markup import escape
from rich.prompt import Prompt, Confirm
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn
from scrapescout.cli.ui import (ACCENT, console, _platform_header)

def smart_scrape_interactive():
    """Scrape any URL: Scrapling fetches it, the configured LLM extracts the data."""
    from scrapescout.scrapers.ai import ai_enabled, ai_extract, llm_name, CONTACT_PROMPT
    from scrapescout.scrapers.fetch import engine_mode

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
    from scrapescout.lead.any_url import lead_from_url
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


def _run_find(query: str, limit: int, confirm: bool = True, new_only: bool = False):
    from scrapescout.prospect.pipeline import export_csv, run
    from scrapescout.prospect.query import parse_query
    from scrapescout.store import Store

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

        store = Store()
        try:
            out = run(plan, per_platform=limit, on_progress=on_progress, store=store, new_only=new_only)
        except KeyboardInterrupt:
            console.print("[yellow]Stopped. Finished leads are kept: run the same search again to continue.[/yellow]")
            return None

    leads, st = out['leads'], out['stats']
    console.print(f"[dim]{st['discovered']} found · {st['scraped']} scraped · {st['filtered_out']} outside "
                  f"follower range · {st['merged']} duplicates merged · {st['failed']} failed[/dim]")
    extra = [(st.get('reused'), 'reused from an earlier run'), (st.get('already_exported'), 'already exported before'),
             (st.get('do_not_contact'), 'on your do-not-contact list')]
    if any(n for n, _ in extra):
        console.print('[dim]' + ' · '.join(f'{n} {what}' for n, what in extra if n) + '[/dim]')
    problems = out['search_problems']
    for platform, why in problems.items():
        console.print(f"[yellow]! {platform}: {escape(why)}[/yellow]")
    if not leads:
        if problems:
            console.print("[yellow]No leads, because the search did not work.[/yellow]")
            if set(problems) - {'twitter', 'bluesky', 'openstreetmap'}:      # the ones a search server helps with
                console.print("[dim]For free, dependable searches run: [bold]scrapescout search-server start[/bold] "
                              "(needs Docker).[/dim]")
        elif st.get('already_exported') and not st['discovered']:
            console.print("[yellow]Everyone this search finds is already in an earlier export. Try other words or another place.[/yellow]")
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
    store.mark_exported(leads)
    if any(l.get('data_credit') for l in leads):
        from scrapescout.prospect.places import CREDIT
        console.print(f"[dim]Business listings: {CREDIT}[/dim]")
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
    from scrapescout.healing.engine import get_cache
    from scrapescout.healing.report import summarize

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
    from scrapescout import livecheck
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


def _run_block(command: str, targets) -> bool:
    """`block`, `unblock` and `blocked`: the do-not-contact list."""
    from scrapescout.store import Store
    with Store() as store:
        if command == 'blocked':
            rows = store.blocked()
            for kind, value in rows:
                console.print(f"  [dim]{kind:<8}[/dim] {escape(value)}")
            if not rows:
                console.print("[dim]Your do-not-contact list is empty.[/dim]")
            return True
        ok = bool(targets)
        for text in targets:
            if command == 'unblock':
                done, message = store.unblock(text), 'removed from the list'
            else:
                done, message = store.block(text), 'will be left out of every export; stored data about it was deleted'
            ok = ok and bool(done)
            if done:
                console.print(f"[green]✓[/green] {escape(text)}: {message}")
            else:
                console.print(f"[red]✗ {escape(text)}: " + ("not on the list" if command == 'unblock' else
                              "not an email, website, phone number, @handle or profile link") + "[/red]")
        if not targets:
            console.print(f"Usage: scrapescout {command} <email, website, phone number, @handle or profile link>")
        return ok


def _run_firecrawl(action: str) -> bool:
    from scrapescout import firecrawl
    try:
        if action == 'start':
            url = firecrawl.start(say=lambda text: console.print(f"[dim]{text}[/dim]"))
            console.print(f"[green]✓[/green] Firecrawl's browser is running at {url}. Business sites that need one will use it.")
        elif action == 'stop':
            console.print("[green]✓[/green] Firecrawl's browser removed." if firecrawl.stop() else "[dim]It was not set up.[/dim]")
        else:
            console.print("Usage: scrapescout firecrawl start|stop")
            return False
        return True
    except firecrawl.ServerError as exc:
        console.print(f"[red]✗ {escape(str(exc))}[/red]")
        return False


def _run_agentreach(action: str) -> bool:
    from scrapescout import agentreach
    if action == 'on':
        try:
            agentreach.turn_on()
        except agentreach.NotReady as exc:
            console.print(f"[red]✗[/red] {escape(str(exc))}")
            return False
        console.print("[green]✓[/green] X profiles are now read through Agent Reach, with your own X login.\n"
                      "[yellow]X does not allow automated reading and may limit or close the account used. "
                      "Use a second account, and small searches.[/yellow]")
    elif action == 'off':
        console.print("[green]✓[/green] X is off." if agentreach.turn_off() else "[dim]It was not on.[/dim]")
    else:
        console.print("Usage: scrapescout agentreach on|off")
        return False
    return True


def _run_search_server(action: str) -> bool:
    from scrapescout import searchserver
    try:
        if action == 'start':
            url = searchserver.start(say=lambda text: console.print(f"[dim]{text}[/dim]"))
            console.print(f"[green]✓[/green] Search server running at {url}. [bold]find[/bold] will use it from now on.")
        elif action == 'stop':
            console.print("[green]✓[/green] Search server removed." if searchserver.stop() else "[dim]No search server was set up.[/dim]")
        else:
            console.print("Usage: scrapescout search-server start|stop")
            return False
        return True
    except searchserver.ServerError as exc:
        console.print(f"[red]✗ {escape(str(exc))}[/red]")
        return False
