"""CSV export shared by every flow: no lost rows, no live spreadsheet formulas."""

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')
_PLAIN_NUMBER = re.compile(r'[+-]?[\d\s().-]+')  # phone numbers and negative counts are not formulas


def cell(value: Any) -> Any:
    """One CSV cell. Text a spreadsheet would run as a formula gets a leading apostrophe."""
    if value is None:
        return ''
    if isinstance(value, (list, tuple, dict)):
        if not value:
            return ''
        if not isinstance(value, dict) and all(isinstance(v, str) for v in value):
            value = ', '.join(value)
        else:
            value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and value.lstrip(' ').startswith(_FORMULA_START) \
            and not _PLAIN_NUMBER.fullmatch(value):
        return "'" + value
    return value


def columns(rows: Iterable[Dict[str, Any]]) -> List[str]:
    """Every key used by any row, in the order first seen."""
    seen: Dict[str, None] = {}
    for row in rows:
        seen.update(dict.fromkeys(row))
    return list(seen)


def write_csv(path: str, rows: List[Dict[str, Any]], fields: Optional[List[str]] = None) -> str:
    """Write rows, leaving out anyone on the do-not-contact list. Without `fields`, all columns are used."""
    from scrapescout.store import allowed
    rows = allowed(rows)
    fields = fields or columns(rows)
    with open(Path(path), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: cell(row.get(k)) for k in fields})
    return str(path)
