"""Metric definitions shared by the dashboard, drill-down and question interface."""
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import re

IST = ZoneInfo('Asia/Kolkata')
REASONS = {'RT01': 'Near expiry', 'RT02': 'Transit damage', 'RT03': 'Wrong SKU',
           'RT04': 'Quality', 'RT05': 'Oversupply', 'RT06': 'Cold-chain breach'}


def local_timestamp(value):
    if not value:
        return None
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        parsed = None
        for fmt in ('%d-%b-%Y %I:%M %p', '%d/%m/%Y %H:%M'):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                pass
        if parsed is None:
            return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(IST).replace(tzinfo=None)
    return parsed.isoformat(sep=' ', timespec='seconds')


def delay_minutes(planned, actual):
    p, a = local_timestamp(planned), local_timestamp(actual)
    if not p or not a:
        return None
    return (datetime.fromisoformat(a) - datetime.fromisoformat(p)).total_seconds() / 60


def quantities(qty, uom, case_pack):
    if qty is None or qty < 0 or not case_pack or case_pack <= 0 or uom not in ('CASE', 'EACH'):
        return None, None
    return (qty, qty * case_pack) if uom == 'CASE' else (qty / case_pack, qty)


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def previous_period(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    days = (b - a).days + 1
    return (a - timedelta(days=days)).isoformat(), (a - timedelta(days=1)).isoformat()


def question_period(question, anchor, fallback):
    """Resolve explicit dates first; relative dates are anchored to the supplied data."""
    q = question.lower()
    d = date.fromisoformat(anchor)
    exact = re.findall(r'\b20\d{2}-\d{2}-\d{2}\b', q)
    if len(exact) >= 2:
        return date.fromisoformat(exact[0]).isoformat(), date.fromisoformat(exact[1]).isoformat()
    if len(exact) == 1:
        return exact[0], exact[0]
    months = {m.lower():i for i,m in enumerate(('January','February','March','April','May','June','July','August','September','October','November','December'),1)}
    explicit_month = re.search(r'\b('+'|'.join(months)+r')\s+(20\d{2})\b',q)
    if explicit_month:
        month,year=months[explicit_month.group(1)],int(explicit_month.group(2))
        start=date(year,month,1)
        end=date(year+1,1,1)-timedelta(days=1) if month==12 else date(year,month+1,1)-timedelta(days=1)
        return start.isoformat(),end.isoformat()
    explicit_year=re.search(r'\b(?:in|for|during)\s+(20\d{2})\b',q)
    if explicit_year:
        year=explicit_year.group(1)
        return year+'-01-01',year+'-12-31'
    if 'last month' in q or 'previous month' in q:
        end = d.replace(day=1) - timedelta(days=1)
        return end.replace(day=1).isoformat(), end.isoformat()
    if 'last week' in q or 'previous week' in q:
        end = d - timedelta(days=d.weekday() + 1)
        return (end - timedelta(days=6)).isoformat(), end.isoformat()
    if 'this month' in q:
        return d.replace(day=1).isoformat(), anchor
    if 'today' in q:
        return anchor, anchor
    if 'yesterday' in q:
        day = (d - timedelta(days=1)).isoformat()
        return day, day
    if 'q1' in q:
        y = int(re.search(r'\b(20\d{2})\b', q).group(1)) if re.search(r'\b(20\d{2})\b', q) else d.year if d.month >= 4 else d.year - 1
        return f'{y}-04-01', f'{y}-06-30'
    if 'last quarter' in q or 'last complete quarter' in q:
        start = date(d.year, ((d.month - 1) // 3) * 3 + 1, 1)
        # A quarter ending on the data anchor is complete.
        next_q = date(start.year + (start.month == 10), 1 if start.month == 10 else start.month + 3, 1)
        if d == next_q - timedelta(days=1):
            return start.isoformat(), anchor
        end = start - timedelta(days=1)
        return date(end.year, ((end.month - 1) // 3) * 3 + 1, 1).isoformat(), end.isoformat()
    return fallback
