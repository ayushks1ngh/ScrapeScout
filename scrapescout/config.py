"""Settings from the environment / .env. SCRAPESCOUT_* wins; older OPENSCRAPPER_* and SCOUT_* still work."""

import os
from pathlib import Path
from typing import Optional

PREFIX = 'SCRAPESCOUT_'
LEGACY_PREFIXES = ('OPENSCRAPPER_', 'SCOUT_')


def env(name: str, default: str = '') -> str:
    """env('PROXY') reads SCRAPESCOUT_PROXY, then the older names. Empty counts as unset."""
    for prefix in (PREFIX, *LEGACY_PREFIXES):
        value = os.environ.get(prefix + name)
        if value not in (None, ''):
            return value
    return default


def flag(name: str) -> bool:
    return env(name).strip().lower() in ('1', 'true', 'yes', 'on')


def number(name: str, default: float) -> float:
    try:
        return float(env(name, str(default)))
    except ValueError:
        return default


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding variables that are already set."""
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, _, val = line.partition('=')
            os.environ.setdefault(key.strip(), val.strip())


def update_env_file(path: Path, name: str, value: str) -> None:
    """Persist a setting under its SCRAPESCOUT_ name and retire lines under older names.

    The file can hold a session cookie and API keys, so only its owner may read it."""
    path = Path(path)
    key, legacy = PREFIX + name, [p + name for p in LEGACY_PREFIXES]
    lines, found = [], False
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines(keepends=True):
            stripped = line.strip()
            if stripped.startswith(tuple(old + '=' for old in legacy)):
                continue
            if stripped.startswith(key + '='):
                lines.append(f'{key}={value}\n')
                found = True
            else:
                lines.append(line if line.endswith('\n') else line + '\n')
    if not found:
        lines.append(f'{key}={value}\n')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text(''.join(lines), encoding='utf-8')
    os.environ[key] = value
    for old in legacy:
        os.environ.pop(old, None)


def env_path() -> Path:
    """Where .env lives. SCRAPESCOUT_ENV overrides; a source checkout keeps its own .env;
    an installed copy uses ./.env if present, else ~/.scrapescout/.env."""
    override = env('ENV')
    if override:
        return Path(override)
    checkout = Path(__file__).resolve().parent.parent
    if (checkout / '.git').exists() or (checkout / '.env').exists():
        return checkout / '.env'
    cwd_env = Path.cwd() / '.env'
    return cwd_env if cwd_env.exists() else home() / '.env'


def home() -> Path:
    """Data folder. A folder from before the rename keeps being used until a new one exists."""
    default, old = Path.home() / '.scrapescout', Path.home() / '.openscrapper'
    if old.is_dir() and not default.exists():
        default = old
    p = Path(env('HOME') or default)
    p.mkdir(parents=True, exist_ok=True)
    return p


def llm_name() -> Optional[str]:
    return env('LLM').strip() or None


def linkedin_cookie() -> str:
    """The li_at cookie, whether saved from Settings or written by hand as LINKEDIN_COOKIE."""
    return (env('LINKEDIN_COOKIE') or os.environ.get('LINKEDIN_COOKIE', '')).strip()
