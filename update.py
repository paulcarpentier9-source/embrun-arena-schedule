#!/usr/bin/env python3
"""Rebuild the Embrun Arena schedule from the EMHA, RDGHA and Ice Dogs sites.

Writes README.md, index.html, schedule.csv and img/week-*.svg.
If any source fails, it stops before writing anything.
"""
import csv, glob, html, io, json, os, re, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from itertools import groupby
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.now(ZoneInfo('America/Toronto')).date()
EMHA = 'https://www.emha-ahme.com/embrunminorhockeyassociation/266967'
RDGHA = 'https://www.russellcoyotes.ca/division/0/20853/masterschedule'
DOGS = 'https://leagues.teamlinkt.com/casselmanembrunicedogs/266663'
DIVISIONS = ['20851', '20852', '20853', '20854', '20855', '24438']
COLOUR = {'EMHA': '#0b57a4', 'RDGHA': '#c4122f', 'Ice Dogs': '#22272e'}
DOT = {'EMHA': '🔵', 'RDGHA': '🔴', 'Ice Dogs': '⚫'}
WEEKS_SHOWN = 3


def fetch(url, data=None):
    req = urllib.request.Request(url, data and urllib.parse.urlencode(data).encode(),
                                 {'User-Agent': 'Mozilla/5.0', 'X-Requested-With': 'XMLHttpRequest'})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode('utf-8-sig')


def clock(s):
    try:
        return datetime.strptime(s.strip(), '%I:%M %p').strftime('%H:%M')
    except ValueError:
        return ''


def text(s):
    parts = [html.unescape(p).strip() for p in re.split(r'<[^>]+>', str(s))]
    return ' + '.join(dict.fromkeys(p for p in parts if p))


def team(s):
    s = re.sub(r'Embrun[ -](?=U\d)', '', s)
    s = re.sub(r'U9Tier', 'U9 Tier ', s)
    s = re.sub(r'\b(U\d+)-?([AB]\d?)\b', r'\1 \2', s)
    return re.sub(r' Practice$', '', s).replace('Icedogs', 'Ice Dogs').strip()


def kind(title, note=''):
    if re.search('cancel', title + note, re.I):
        return 'Cancelled'
    if re.search(r'pra[c]?tice', title, re.I):
        return 'Practice (half ice)' if re.search('half.?ice', title + note, re.I) else 'Practice'
    return 'Game' if re.search(r'game| vs | @ ', title, re.I) else 'Event'


def teamlinkt(group, url, season, location):
    rows, total = [], 1
    while len(rows) < total:
        page = json.loads(fetch(url, dict(
            length=100, start=len(rows), type='schedule', is_league_site=1, show_team_links=1,
            season_id=season, show_games_only=0, schedule_type='regular_season', status='all',
            location_id=location, team_id='all', prev_team_id='all')))
        total = page['recordsTotal']
        if not page['data']:
            break
        rows += page['data']
    if not rows or len(rows) < total:
        raise SystemExit(f'{group}: got {len(rows)} of {total} sessions')
    out = []
    for r in rows:
        day = datetime.strptime(text(r['0']), '%a %b %d, %Y').date()
        start, _, end = text(r['1']).partition(' - ')
        home, away, title = text(r['3']), text(r['4']), text(r['2'])
        out.append((day.isoformat(), clock(start), clock(end), group,
                    team(home + (' vs ' + away if away else '')), kind(title)))
    return out


def rdgha(division):
    raw = fetch(f'https://www.russellcoyotes.ca/calendar/master-schedule/2416.csv?SID=14171&DID={division}')
    if not raw.startswith('Date,Start Time'):
        raise SystemExit(f'RDGHA {division}: unexpected file')
    return [(r['Date'], clock(r['Start Time']), clock(r['End Time']), 'RDGHA', team(r['Event']),
             kind(r['Event'], f"{r['Details'] or ''} {r['Status'] or ''}"))
            for r in csv.DictReader(io.StringIO(raw)) if 'Embrun Arena' in r['Location']]


def load():
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(teamlinkt, 'EMHA', 'https://www.emha-ahme.com/leagues/getAllEvents/24742', 57108, 1453760),
                pool.submit(teamlinkt, 'Ice Dogs', 'https://leagues.teamlinkt.com/leagues/getAllEvents/24720', 56185, 1453613)]
        jobs += [pool.submit(rdgha, d) for d in DIVISIONS]
        parts = [j.result() for j in jobs]
    if not any(parts[2:]):
        raise SystemExit('RDGHA: no sessions found')
    return sorted({e for p in parts for e in p if e[0] >= TODAY.isoformat()})


def day_of(s):
    return datetime.strptime(s, '%Y-%m-%d').date()


def nice(t):
    return datetime.strptime(t, '%H:%M').strftime('%I:%M %p').lstrip('0') if t else ''


def span(e):
    if not e[1]:
        return 'Time to be set'
    return nice(e[1]) + (' – ' + nice(e[2]) if e[2] else '')


def sunday(d):
    return d - timedelta(days=(d.weekday() + 1) % 7)


def week_name(s):
    return f'{s:%B} {s.day} – {s + timedelta(6):%B} {(s + timedelta(6)).day}, {(s + timedelta(6)).year}'


def wrap(s, chars):
    lines = ['']
    for w in s.split():
        if lines[-1] and len(lines[-1]) + len(w) + 1 > chars:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + ' ' + w).strip()
    return lines


def week_svg(start, events):
    L, T, CW, HH, H0 = 62, 104, 160, 58, 7
    mins = lambda t: int(t[:2]) * 60 + int(t[3:])
    timed = [e for e in events if e[1]]
    end = lambda e: mins(e[2]) if e[2] and e[2] > e[1] else mins(e[1]) + 60
    H1 = max([21] + [-(-end(e) // 60) for e in timed])
    H0 = min([H0] + [mins(e[1]) // 60 for e in timed])
    W, H = L + CW * 7 + 14, T + (H1 - H0) * HH + 16
    esc = html.escape
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
         'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif" role="img">',
         f'<title>Embrun Arena, {esc(week_name(start))}</title>',
         f'<rect width="{W}" height="{H}" rx="12" fill="#fff" stroke="#cfd8e3"/>',
         f'<text x="18" y="37" font-size="23" font-weight="700" fill="#14202e">{esc(week_name(start))}</text>']
    x = W - 330
    for g, c in COLOUR.items():
        o.append(f'<rect x="{x}" y="22" width="15" height="15" rx="4" fill="{c}"/>'
                 f'<text x="{x+22}" y="35" font-size="15" fill="#14202e">{g}</text>')
        x += 105
    for i in range(7):
        d, x = start + timedelta(i), L + i * CW
        if i in (0, 6):
            o.append(f'<rect x="{x}" y="56" width="{CW}" height="{H-72}" fill="#f1f6fb"/>')
        o.append(f'<text x="{x+CW/2}" y="85" text-anchor="middle" font-size="16" font-weight="600" '
                 f'fill="#14202e">{d:%a %b} {d.day}</text>')
        o.append(f'<line x1="{x}" y1="56" x2="{x}" y2="{H-16}" stroke="#dbe3ec"/>')
    for h in range(H0, H1 + 1):
        y = T + (h - H0) * HH
        o.append(f'<line x1="{L}" y1="{y}" x2="{W-14}" y2="{y}" stroke="#dbe3ec"/>')
        if h < H1:
            o.append(f'<text x="{L-8}" y="{y+14}" text-anchor="end" font-size="12.5" fill="#526173">'
                     f'{h % 12 or 12} {"AM" if h < 12 else "PM"}</text>')
    for i in range(7):
        todays = [e for e in timed if e[0] == (start + timedelta(i)).isoformat()]
        if not todays:
            past = start + timedelta(i) < TODAY
            o.append(f'<text x="{L+i*CW+CW/2}" y="{T+34}" text-anchor="middle" font-size="13" '
                     f'fill="#526173">{"Past" if past else "Nothing scheduled"}</text>')
        clusters = []
        for e in todays:
            if clusters and mins(e[1]) < max(end(z) for z in clusters[-1]):
                clusters[-1].append(e)
            else:
                clusters.append([e])
        for cl in clusters:
            lanes = []
            place = []
            for e in cl:
                k = next((n for n, z in enumerate(lanes) if z <= mins(e[1])), len(lanes))
                lanes[k:k+1] = [end(e)]
                place.append(k)
            w = (CW - 6) / len(lanes)
            for e, k in zip(cl, place):
                x = L + i * CW + 3 + k * w
                y = T + (mins(e[1]) - H0 * 60) * HH / 60 + 1.5
                hgt = (end(e) - mins(e[1])) * HH / 60 - 3
                game, off = e[5] == 'Game', e[5] == 'Cancelled'
                fill = '#7a8694' if off else COLOUR[e[3]]
                o.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w-2:.1f}" height="{hgt:.1f}" rx="6" fill="{fill}"'
                         + (' stroke="#ffc21a" stroke-width="3"' if game else '') + '/>')
                lines = wrap(('GAME: ' if game else 'OFF: ' if off else '') + e[4], int((w - 10) / 6.6))
                if len(lines) < 3 and hgt > 40:
                    lines.append(nice(e[1]).replace(':00', '') + ('' if len(lanes) > 1 else ' – ' + nice(e[2]).replace(':00', '') if e[2] else ''))
                for n, s in enumerate(lines[:max(1, int((hgt - 6) / 15))]):
                    o.append(f'<text x="{x+6:.1f}" y="{y+16+n*15:.1f}" font-size="12.5" '
                             f'{"font-weight=\"600\" " if n == 0 else ""}fill="#fff">{esc(s)}</text>')
    return '\n'.join(o + ['</svg>', ''])


def table(events, last):
    out = ['| Day | Time | Group | Team | Session |', '|---|---|---|---|---|']
    by = {d: list(g) for d, g in groupby(events, key=lambda e: e[0])}
    d, stop = last
    while d <= stop:
        label = f'**{d:%a %b} {d.day}**'
        rows = by.get(d.isoformat())
        if not rows:
            out.append(f'| {label} | | | *Nothing scheduled* | |')
        for n, e in enumerate(rows or []):
            k = '🏒 **Game**' if e[5] == 'Game' else e[5]
            t = e[4].replace('|', '/').replace('<', '&lt;')
            out.append(f'| {label if n == 0 else ""} | {span(e)} | {DOT[e[3]]} {e[3]} | {t} | {k} |')
        d += timedelta(1)
    return out


def readme(events, weeks):
    asof = f'{TODAY:%A, %B} {TODAY.day}, {TODAY.year}'
    o = ['<div align="center">', '', '# 🏒 Embrun Arena schedule', '',
         'Palais des Sports, 6 Blais Street, Embrun', '',
         '🔵 **EMHA** &nbsp;&nbsp; 🔴 **RDGHA** &nbsp;&nbsp; ⚫ **Ice Dogs**', '',
         f'Last updated {asof}', '', '</div>', '']
    nxt = next((e[0] for e in events if e[0] >= TODAY.isoformat()), None)
    if nxt:
        d = day_of(nxt)
        o += [f'**Next day with sessions, as of this update:** {d:%A, %B} {d.day}', '']
    games = [e for e in events if e[5] == 'Game']
    o += ['## Upcoming games', '']
    o += [f'- 🏒 **{day_of(e[0]):%a %b} {day_of(e[0]).day}**, {span(e)}: {e[4]} ({e[3]})' for e in games] or ['No games posted yet.']
    o += ['', '## Coming weeks', '']
    for n, (s, _) in enumerate(weeks[:WEEKS_SHOWN], 1):
        o += [f'![Calendar for {week_name(s)}; the same sessions are listed below](img/week-{n}.svg)', '']
    o += ['## Full list', '', 'Tap a week to open it.', '']
    if events:
        s, stop, by = sunday(TODAY), day_of(events[-1][0]), dict(weeks)
        first = True
        while s <= stop:
            ev = by.get(s, [])
            o += [f'<details{" open" if ev and first else ""}>',
                  f'<summary><b>{week_name(s)}</b> ({len(ev)} session{"" if len(ev) == 1 else "s"})</summary>', '']
            first = first and not ev
            o += table(ev, (max(s, TODAY), min(s + timedelta(6), stop))) + ['', '</details>', '']
            s += timedelta(7)
    o += ['---', '', 'Refreshed weekly, so times can change between updates. "Nothing scheduled" means these three '
          'groups have nothing posted, not that the ice is open.', '',
          f'Sources: [EMHA]({EMHA}) · [RDGHA]({RDGHA}) · [Ice Dogs]({DOGS}). '
          'Also available as a [spreadsheet file](schedule.csv).', '']
    return '\n'.join(o)


def page(events):
    data = json.dumps([[*e[:1], span(e), *e[3:]] for e in events], ensure_ascii=False).replace('<', '\\u003c')
    t = open(os.path.join(HERE, 'template.html'), encoding='utf-8').read()
    return t.replace('/*DATA*/[]', data).replace('{{ASOF}}', f'{TODAY:%B} {TODAY.day}, {TODAY.year}')


def main():
    events = load()
    weeks = [(s, list(g)) for s, g in groupby(events, key=lambda e: sunday(day_of(e[0])))]
    svgs = [week_svg(s, ev) for s, ev in weeks[:WEEKS_SHOWN]]
    files = {'README.md': readme(events, weeks), 'index.html': page(events)}
    files.update({f'img/week-{n}.svg': s for n, s in enumerate(svgs, 1)})
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(
        [('Date', 'Start', 'End', 'Group', 'Team', 'Session'), *events])
    files['schedule.csv'] = buf.getvalue()
    os.makedirs(os.path.join(HERE, 'img'), exist_ok=True)
    for old in glob.glob(os.path.join(HERE, 'img', 'week-*.svg')):
        os.remove(old)
    for name, body in files.items():
        with open(os.path.join(HERE, name), 'w', encoding='utf-8') as f:
            f.write(body)
    count = {g: sum(e[3] == g for e in events) for g in COLOUR}
    print(f'{TODAY}: {len(events)} upcoming sessions {count}, games: {sum(e[5] == "Game" for e in events)}')


if __name__ == '__main__':
    main()
