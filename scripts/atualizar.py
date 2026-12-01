import base64
import collections
import datetime as dt
import html
import hashlib
import json
import os
import pathlib
import sys
import subprocess
import tempfile
import re
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc

def api(path, token, method='GET', data=None, allowed=()):
    url = 'https://api.github.com' + path
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                 'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'LusiadasCraft-Stats',
                 'Content-Type': 'application/json'}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            return json.load(response), response.headers.get('Link', '')
    except urllib.error.HTTPError as error:
        if error.code in allowed:
            return None, ''
        raise

def pages(path, token, allowed=()):
    path += ('&' if '?' in path else '?') + 'per_page=100'
    while path:
        data, link = api(path, token, allowed=allowed)
        if data is None:
            return
        yield from data
        path = None
        for part in link.split(','):
            if 'rel="next"' in part:
                url = part.split('<', 1)[1].split('>', 1)[0]
                parsed = urllib.parse.urlsplit(url)
                if parsed.scheme != 'https' or parsed.netloc != 'api.github.com':
                    raise ValueError('URL de paginação inválido')
                path = parsed.path + '?' + parsed.query
                break

def date(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))

def fmt(n):
    return f'{n:,}'.replace(',', ' ')

def safe(s):
    return html.escape(str(s), quote=False).replace('|', '&#124;').replace('\n', ' ').replace('\r', ' ').replace('[', '&#91;').replace(']', '&#93;').replace('`', '&#96;').replace('*', '&#42;').replace('_', '&#95;').replace('\\', '&#92;').replace('@', '&#64;')

def esc(value):
    return html.escape(str(value), quote=True)


def svg_start(width, height, label):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}">',
            f'<rect x="0.5" y="0.5" width="{width-1}" height="{height-1}" rx="12" fill="#0d1117" stroke="#30363d"/>',
            '<g font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Arial,sans-serif">']


def svg_end(parts):
    return '\n'.join(parts + ['</g></svg>']) + '\n'


def graph(days, today):
    first = today - dt.timedelta(days=364)
    start = first - dt.timedelta(days=first.weekday())
    colors = ['#21262d', '#0e4429', '#006d32', '#26a641', '#39d353']
    positive = sorted(v for v in days.values() if v > 0)
    maximum = max(positive, default=1)
    parts = svg_start(840, 201, 'Atividade de desenvolvimento nos últimos 365 dias')
    parts += [f'<text x="22" y="30" font-size="16" font-weight="600" fill="#e6edf3">{fmt(sum(days.values()))} commits nos últimos 365 dias</text>',
              '<text x="818" y="30" text-anchor="end" font-size="11" fill="#8b949e">Histórico de desenvolvimento</text>',
              '<g font-size="11" fill="#8b949e">']
    months = ['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez']
    for i, label in [(0,'Seg'),(2,'Qua'),(4,'Sex')]:
        parts.append(f'<text x="18" y="{74+i*14}">{label}</text>')
    for i in range((today-start).days+1):
        day = start + dt.timedelta(days=i)
        if day < first:
            continue
        x, y = 52+(i//7)*14, 63+(i%7)*14
        if day == first or (i % 7 == 0 and day.day <= 7 and (day-first).days >= 20):
            parts.append(f'<text x="{x}" y="54">{months[day.month-1]}</text>')
        n = days.get(day, 0)
        level = 0 if n == 0 else min(4, 1 + (n-1)*4//maximum)
        parts.append(f'<rect x="{x}" y="{y}" width="11" height="11" rx="2" fill="{colors[level]}"><title>{day.isoformat()}: {n} commits</title></rect>')
    parts.append('<text x="22" y="181">Cada quadrado representa um dia.</text>')
    parts.append('<text x="655" y="181">Menos</text>')
    for i, c in enumerate(colors):
        parts.append(f'<rect x="{698+i*14}" y="171" width="11" height="11" rx="2" fill="{c}"/>')
    parts.append('<text x="774" y="181">Mais</text></g>')
    return svg_end(parts)


LANG_COLORS = {'Java':'#b07219','Kotlin':'#A97BFF','Python':'#3572A5','JavaScript':'#f1e05a',
    'TypeScript':'#3178c6','HTML':'#e34c26','CSS':'#563d7c','Shell':'#89e051','Go':'#00ADD8',
    'Rust':'#dea584','C':'#555555','C++':'#f34b7d','C#':'#178600','Lua':'#7b83eb',
    'PHP':'#777bb4','Ruby':'#701516','Dockerfile':'#384d54','Swift':'#F05138', 'Vue':'#41b883',
    'YAML':'#cb171e','PowerShell':'#5391fe','Batchfile':'#C1F12E','SCSS':'#c6538c', 'Assembly':'#6E4C13'}


def language_graph(languages):
    items = [(k,v) for k,v in languages.most_common() if v > 0]
    total = sum(v for _,v in items)
    height = 98 + 29*((len(items)+2)//3 or 1)
    parts = svg_start(840, height, 'Distribuição das linguagens de programação')
    if not total:
        parts.append('<text x="24" y="45" font-size="14" fill="#8b949e">Sem dados disponíveis.</text>')
        return svg_end(parts)
    parts += [f'<text x="24" y="29" fill="#8b949e" font-size="12">{len(items)} linguagens</text>',
              '<defs><clipPath id="bar"><rect x="24" y="43" width="792" height="15" rx="7.5"/></clipPath></defs>',
              '<g clip-path="url(#bar)">']
    palette = ['#58a6ff','#f778ba','#56d364','#d29922','#a5d6ff','#ffa657','#d2a8ff','#79c0ff']
    used = set(LANG_COLORS.values())
    assigned = []
    for i,(lang,size) in enumerate(items):
        color = LANG_COLORS.get(lang)
        if color is None:
            color = next((c for c in palette if c not in used), None)
            if color is None:
                color = f'hsl({(i*137)%360},65%,65%)'
            used.add(color)
        assigned.append((lang,size,color))
    offset = 0
    for lang,size,color in assigned:
        x = 24 + 792*offset/total
        offset += size
        end = 24 + 792*offset/total
        parts.append(f'<rect x="{x:.5f}" y="43" width="{end-x:.5f}" height="15" fill="{color}"><title>{esc(lang)}: {size/total*100:.2f}%</title></rect>')
    parts.append('</g>')
    for i,(lang,size,color) in enumerate(assigned):
        x = 24 + (i%3)*264
        y = 85 + (i//3)*29
        percent = f'{size/total*100:.1f}'.replace('.', ',') if size/total >= .001 else '&lt;0,1'
        name = lang if len(lang)<=23 else lang[:22]+'…'
        parts += [f'<circle cx="{x+5}" cy="{y-4}" r="5" fill="{color}"/>',
                  f'<text x="{x+17}" y="{y}" font-size="12" font-weight="600" fill="#e6edf3">{esc(name)}<title>{esc(lang)}</title></text>',
                  f'<text x="{x+245}" y="{y}" text-anchor="end" font-size="12" fill="#8b949e">{percent}%</text>']
    return svg_end(parts)


def metrics_graph(metrics):
    parts = svg_start(840, 208, '; '.join(f'{label}: {fmt(value)}' for label,value in metrics))
    for i,(label,value) in enumerate(metrics):
        x,y = 16+(i%4)*204,16+(i//4)*94
        parts += [f'<rect x="{x}" y="{y}" width="196" height="82" rx="9" fill="#161b22" stroke="#30363d"/>',
                  f'<rect x="{x+12}" y="{y+14}" width="3" height="14" rx="1.5" fill="#58a6ff"/>',
                  f'<text x="{x+22}" y="{y+25}" font-size="11" fill="#8b949e">{esc(label)}</text>',
                  f'<text x="{x+13}" y="{y+61}" font-size="25" font-weight="700" fill="#e6edf3">{fmt(value)}</text>']
    return svg_end(parts)


def scan(repo, reader, full=True):
    """Histórico alcançável a partir do ramo principal, fixado no SHA inicial."""
    path = '/repos/' + repo['full_name']
    ref = urllib.parse.quote(repo['default_branch'], safe='')
    head, _ = api(path + '/commits?sha=' + ref + '&per_page=1', reader, allowed=(409,))
    if not head:
        return {'stamp': None, 'sha': None, 'commits': {}, 'authors': {}}
    stamp = date(head[0]['commit']['committer']['date'])
    result = {'stamp': stamp, 'sha': head[0]['sha'], 'commits': {}, 'authors': {}}
    if not full:
        return result
    endpoint = path + '/commits?sha=' + urllib.parse.quote(head[0]['sha'], safe='')
    for c in pages(endpoint, reader):
        author = c.get('author') or {}
        raw = c['commit'].get('author') or {}
        login = author.get('login', '')
        # Nunca publicar nomes Git livres ou endereços de email.
        if not re.fullmatch(r'[A-Za-z0-9-]+(?:\[bot\])?', login):
            login = ''
        if author.get('id'):
            ident = ('github', str(author['id']))
        elif raw.get('email'):
            ident = ('email', raw['email'].strip().casefold())
        else:
            ident = None
        if login.casefold() == 'lusiadas-craft':
            ident = None
        if ident:
            result['authors'][ident] = login
        result['commits'][c['sha']] = (date(c['commit']['committer']['date']), ident)
    return result


def physical_lines(data):
    """Conta linhas físicas em texto, incluindo comentários e linhas vazias."""
    if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
        encoding = 'utf-32'
    elif data.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding = 'utf-16'
    else:
        if b'\x00' in data:
            return 0
        encoding = 'utf-8-sig'
    try:
        value = data.decode(encoding)
    except UnicodeError:
        if encoding != 'utf-8-sig':
            return 0
        # Suporte a ficheiros de texto em encodings ocidentais antigos.
        try:
            value = data.decode('cp1252')
        except UnicodeError:
            return 0
    if any(ord(c)<32 and c not in '\t\n\r\f' or 127 <= ord(c) <= 159 for c in value):
        return 0
    value = value.replace('\r\n','\n').replace('\r','\n')
    return value.count('\n') + int(bool(value) and not value.endswith('\n'))


def count_code(repo, sha, token):
    """Conta todos os ficheiros de texto versionados na revisão, sem checkout."""
    if sha is None:
        return 0
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('Revisão inválida')
    if not re.fullmatch(r'lusiadascraft/[A-Za-z0-9_.-]+', repo['full_name'], re.I):
        raise ValueError('Repositório inválido')
    env = {k: v for k, v in os.environ.items() if k not in (
        'TOKEN_LEITURA', 'PROJETOS_PRIVADOS', 'GITHUB_TOKEN', 'GH_TOKEN',
        'GIT_CONFIG_COUNT', 'GIT_CONFIG_PARAMETERS') and not k.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_'))}
    env.update({'GIT_TERMINAL_PROMPT': '0', 'GIT_CONFIG_NOSYSTEM': '1',
                'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_LFS_SKIP_SMUDGE': '1'})
    auth = base64.b64encode(('x-access-token:' + token).encode()).decode()
    fetch_env = dict(env, GIT_CONFIG_COUNT='1',
                     GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',
                     GIT_CONFIG_VALUE_0='AUTHORIZATION: basic ' + auth)
    def run(args, cwd, run_env=env):
        return subprocess.run(args, cwd=cwd, env=run_env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=240).stdout
    with tempfile.TemporaryDirectory(prefix='luso-count-') as tmp:
        run(['git', 'init', '--quiet'], tmp)
        run(['git', 'fetch', '--quiet', '--depth=1', '--no-tags',
             'https://github.com/' + repo['full_name'] + '.git', sha], tmp, fetch_env)
        entries = run(['git', 'ls-tree', '-r', '-z', 'FETCH_HEAD'], tmp)
        blobs = collections.Counter()
        for entry in entries.split(b'\x00'):
            if not entry:
                continue
            mode, kind, oid = entry.split(b'\t',1)[0].split()
            if kind == b'blob' and mode in (b'100644', b'100755'):
                blobs[oid] += 1
        if not blobs:
            return 0
        total = 0
        # Ficheiros com o mesmo conteúdo contam uma vez por caminho.
        # Só SHA internos são enviados ao Git; nenhum nome é registado.
        with tempfile.TemporaryFile() as batch:
            for oid in blobs:
                batch.write(oid+b'\n')
            batch.seek(0)
            with subprocess.Popen(['git','cat-file','--batch'], cwd=tmp, env=env,
                                  stdin=batch, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
                try:
                    for oid, copies in blobs.items():
                        header = proc.stdout.readline().split()
                        if len(header)!=3 or header[0]!=oid or header[1]!=b'blob':
                            raise ValueError('Objeto Git inválido')
                        size = int(header[2])
                        data = proc.stdout.read(size)
                        if len(data)!=size or proc.stdout.read(1)!=b'\n':
                            raise ValueError('Objeto Git incompleto')
                        total += physical_lines(data)*copies
                    if proc.wait(timeout=240):
                        raise ValueError('Falha ao ler objetos Git')
                finally:
                    if proc.poll() is None:
                        proc.kill()
        return total


def contributor_text(repo, result):
    authors = result['authors']
    names = sorted({login for login in authors.values() if login}, key=str.casefold)
    links = [f'[{safe(n)}](https://github.com/{urllib.parse.quote(n, safe="-")})' if not n.endswith('[bot]') else safe(n) for n in names]
    return f'**{fmt(len(authors))}**' + (' · ' + ', '.join(links) if links else '')


def build(cfg, reader, now):
    org = 'lusiadascraft'
    today = now.date()
    cutoff = now - dt.timedelta(days=30)
    graph_start = today - dt.timedelta(days=364)
    exclude = {x.casefold() for x in cfg['excluir']} | {'.github', 'github-stats'}
    repos = [r for r in pages(f'/orgs/{org}/repos?type=all', reader)
             if not r['archived'] and not r['disabled'] and r['name'].casefold() not in exclude]
    if not repos:
        raise ValueError('Nenhum repositório elegível')
    commits, authors = {}, set()
    daily, languages = collections.Counter(), collections.Counter()
    latest = []
    lines = {}
    for r in repos:
        result = scan(r, reader, full=not r['fork'])
        if result['stamp'] is not None:
            latest.append((result['stamp'], r, result))
        if r['fork']:
            continue
        lines[r['name']] = count_code(r, result['sha'], reader)
        commits.update(result['commits'])
        authors.update(result['authors'])
        lang, _ = api('/repos/' + r['full_name'] + '/languages', reader)
        languages.update(lang)
    for stamp, _ in commits.values():
        if graph_start <= stamp.date() <= today:
            daily[stamp.date()] += 1
    latest.sort(key=lambda t: (t[0], t[1]['name'].casefold()), reverse=True)
    recent_count = sum(cutoff <= stamp <= now for stamp, _ in commits.values())
    active = sum(cutoff <= t <= now for t, r, _ in latest if not r['fork'])
    private_count = sum(r['private'] for r in repos)
    metrics = [('Repositórios', len(repos)), ('Públicos', len(repos)-private_count),
               ('Privados', private_count), ('Total de commits', len(commits)),
               ('Commits nos últimos 30 dias', recent_count), ('Projetos ativos', active),
               ('Contribuidores', len(authors)), ('Linhas totais', sum(lines.values()))]
    asset = 'https://raw.githubusercontent.com/lusiadascraft/.github/HEAD/profile/'
    activity_svg, languages_svg, metrics_svg = graph(daily, today), language_graph(languages), metrics_graph(metrics)
    def image_url(name, svg):
        return asset + name + '?v=' + hashlib.sha256(svg.encode()).hexdigest()[:12]
    alt = ' · '.join(f'{label}: {fmt(value)}' for label,value in metrics)
    md = ['<!-- Ficheiro gerado automaticamente. -->', '',
          '## Sobre nós', '', cfg['sobre'], '',
          '## O nosso desenvolvimento', '',
          f'![{alt}]({image_url("estatisticas.svg", metrics_svg)})', '',
          '## Atividade de desenvolvimento', '',
          f'![Atividade de desenvolvimento nos últimos 365 dias]({image_url("atividade.svg", activity_svg)})', '',
          '## Projetos atualizados recentemente', '',
          '| Projeto | Último commit (UTC) | Total de commits | Linhas totais | Contribuidores |',
          '| :--- | :---: | ---: | ---: | :--- |']
    for i, (stamp, r, result) in enumerate(latest[:3], 1):
        if r['fork']:
            result = scan(r, reader)
            if result['stamp'] != stamp:
                raise ValueError('Histórico alterado durante a recolha')
            stamp = result['stamp']
            lines[r['name']] = count_code(r, result['sha'], reader)
        name = safe(r['name']) if r['private'] else f'[{safe(r["name"])}](https://github.com/{org}/{urllib.parse.quote(r["name"], safe="")})'
        if r['fork']:
            name += ' (fork)'
        md.append(f'| **{name}** | {stamp:%d/%m/%Y %H:%M} | {fmt(len(result["commits"]))} | {fmt(lines[r["name"]])} | {contributor_text(r, result)} |')
    if not latest:
        md.append('| Sem atividade disponível | — | — | — | — |')
    md += ['', '## Linguagens de programação', '',
           f'![Distribuição das linguagens de programação]({image_url("linguagens.svg", languages_svg)})', '',
           '## Ligações', '', '[Website](https://lusiadascraft.com) · [GitHub](https://github.com/lusiadascraft)', '']
    return '\n'.join(md), activity_svg, languages_svg, metrics_svg


def main():
    cfg = json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    reader = os.environ.get('TOKEN_LEITURA', '')
    if not reader:
        raise ValueError('Token em falta')
    md, activity, langs, metrics = build(cfg, reader, dt.datetime.now(UTC))
    for name, content in [('README.md', md), ('atividade.svg', activity),
                          ('linguagens.svg', langs), ('estatisticas.svg', metrics)]:
        (ROOT/'profile'/name).write_text(content, encoding='utf-8')
    print('Estatísticas geradas com sucesso.')


if __name__ == '__main__':
    try:
        main()
    except urllib.error.HTTPError as error:
        print(f'Erro da API do GitHub: HTTP {error.code}. Verifica o acesso e os limites da API.', file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        import traceback
        print(f'Erro: {type(error).__name__}', file=sys.stderr)
        for frame in traceback.extract_tb(error.__traceback__):
            print(f'{frame.name} | Linha {frame.lineno}', file=sys.stderr)

        sys.exit(1)
