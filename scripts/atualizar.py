import base64
import collections
import datetime as dt
import html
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

def graph(days, today):
    start = today - dt.timedelta(days=364)
    start -= dt.timedelta(days=start.weekday())
    colors = ['#dbe1e8', '#9be9a8', '#40c463', '#30a14e', '#216e39']
    positive = sorted(v for v in days.values() if v > 0)
    thresholds = [positive[(len(positive)-1)*i//4] for i in (1, 2, 3)] if positive else [1, 2, 3]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="750" height="155" viewBox="0 0 750 155" role="img" aria-label="Atividade de desenvolvimento nos últimos 365 dias">', '<rect width="750" height="155" rx="8" fill="#f6f8fa"/>', '<g font-family="Arial,sans-serif" font-size="11" fill="#57606a">']
    months = ['Jan','Fev','Mar','Abr','Mai','Jun','Jul','Ago','Set','Out','Nov','Dez']
    for i, label in [(0,'Seg'),(2,'Qua'),(4,'Sex')]:
        parts.append(f'<text x="8" y="{38+i*13}">{label}</text>')
    last_month = None
    for i in range((today-start).days+1):
        day = start + dt.timedelta(days=i)
        x, y = 40+(i//7)*13, 28+(i%7)*13
        if day < today - dt.timedelta(days=364):
            continue
        if day.month != last_month and (i % 7 == 0 or i == 0 or last_month is None):
            parts.append(f'<text x="{x}" y="19">{months[day.month-1]}</text>')
            last_month = day.month
        n = days.get(day, 0)
        level = 0 if n == 0 else 1 + sum(n > t for t in thresholds)
        parts.append(f'<rect x="{x}" y="{y}" width="10" height="10" rx="2" fill="{colors[level]}"><title>{day.isoformat()}: {n} commits</title></rect>')
    parts.append('<text x="542" y="141">Menos</text>')
    for i, c in enumerate(colors):
        parts.append(f'<rect x="585" y="131" width="10" height="10" rx="2" fill="{c}" transform="translate({i*13} 0)"/>')
    parts.append('<text x="653" y="141">Mais</text></g></svg>')
    return '\n'.join(parts) + '\n'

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
        if ident:
            result['authors'][ident] = login
        result['commits'][c['sha']] = (date(c['commit']['committer']['date']), ident)
    return result


def count_code(repo, sha, token):
    """Conta linhas físicas de código na revisão exata, sem executar código do projeto."""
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
        run(['git', '-c', 'core.hooksPath=' + os.devnull, 'checkout', '--quiet', '--detach', 'FETCH_HEAD'], tmp)
        report = json.loads(run(['cloc', '--vcs=git', '--json', '--quiet', '--skip-uniqueness',
                                 '--exclude-dir=vendor,node_modules,dist,build,target,.gradle'], tmp))
        # cloc pode não produzir SUM quando não existem ficheiros reconhecidos.
        return int(report.get('SUM', {}).get('code', 0))


def contributor_text(repo, result, private):
    authors = result['authors']
    settings = private.get(repo['name'], {}) if repo['private'] else {}
    permitted = settings.get('contribuidores', [])
    names = sorted({login for login in authors.values() if login and (
        not repo['private'] or permitted == '*' or login.casefold() in {v.casefold() for v in permitted}
    )}, key=str.casefold)
    # Links explícitos, sem menções que possam gerar notificações.
    links = [f'[{safe(n)}](https://github.com/{urllib.parse.quote(n, safe="-")})' if not n.endswith('[bot]') else safe(n) for n in names]
    hidden = len(authors) - len(names)
    detail = ', '.join(links)
    if hidden > 0:
        text = f'{hidden} não identificado(s) publicamente'
        detail = f'{detail}; {text}' if detail else text
    return f'**{fmt(len(authors))}**' + (f' ({detail})' if detail else '')


def build(cfg, private, reader, now):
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
    md = ['<!-- Ficheiro gerado automaticamente. -->', '',
          '## Sobre nós', '', cfg['sobre'], '',
          '## O nosso desenvolvimento', '',
          '| Repositórios | Públicos | Privados |', '| :---: | :---: | :---: |',
          f'| **{fmt(len(repos))}** | **{fmt(len(repos)-private_count)}** | **{fmt(private_count)}** |', '',
          '| Total de commits | Commits nos últimos 30 dias | Projetos ativos | Contribuidores | Linhas de código |',
          '| :---: | :---: | :---: | :---: | :---: |',
          f'| **{fmt(len(commits))}** | **{fmt(recent_count)}** | **{fmt(active)}** | **{fmt(len(authors))}** | **{fmt(sum(lines.values()))}** |', '',
          '## Atividade de desenvolvimento', '',
          '![Atividade de desenvolvimento nos últimos 365 dias](https://raw.githubusercontent.com/lusiadascraft/.github/HEAD/profile/atividade.svg)', '',
          '## Projetos atualizados recentemente', '',
          '| Projeto | Visibilidade | Último commit (UTC) | Total de commits | Linhas de código | Contribuidores |',
          '| --- | --- | --- | ---: | ---: | --- |']
    for i, (stamp, r, result) in enumerate(latest[:3], 1):
        if r['fork']:
            result = scan(r, reader)
            if result['stamp'] != stamp:
                raise ValueError('Histórico alterado durante a recolha')
            stamp = result['stamp']
            lines[r['name']] = count_code(r, result['sha'], reader)
        if r['private']:
            name = safe(private.get(r['name'], {}).get('nome', f'Projeto privado {i}'))
        else:
            name = f'[{safe(r["name"])}](https://github.com/{org}/{urllib.parse.quote(r["name"], safe="")})'
        if r['fork']:
            name += ' (fork)'
        md.append(f'| {name} | {"Privado" if r["private"] else "Público"} | {stamp:%d/%m/%Y %H:%M} | {fmt(len(result["commits"]))} | {fmt(lines[r["name"]])} | {contributor_text(r, result, private)} |')
    if not latest:
        md.append('| Sem atividade disponível | — | — | — | — | — |')
    md += ['', '## Linguagens de programação', '']
    total = sum(languages.values())
    if total:
        md += ['| Linguagem | Percentagem |', '| --- | ---: |']
        for lang, size in languages.most_common():
            percentage = f'{size/total*100:.1f}'.replace('.', ',')
            md.append(f'| {safe(lang)} | {percentage}% |')
    else:
        md.append('Sem dados disponíveis.')
    md += ['', '## Ligações', '', '[Website](https://lusiadascraft.com) · [GitHub](https://github.com/lusiadascraft)', '', '---', '',
           'Estatísticas dos repositórios autorizados, públicos e privados, não arquivados. Totais globais sem forks e sem commits repetidos. Histórico do ramo principal; os totais por fork incluem o histórico herdado. Projetos ativos: último commit nos últimos 30 dias. Contribuidores: autores identificáveis (incluindo contas de automação); os nomes privados só aparecem quando autorizados. Linhas de código: soma das linhas reconhecidas pelo cloc na versão atual do ramo principal, sem comentários nem linhas em branco; exclui as pastas vendor, node_modules, dist, build, target e .gradle. Não inclui forks no total global. Linguagens calculadas por bytes de código. Atualização automática a cada hora.', '']
    return '\n'.join(md), graph(daily, today)


def main():
    cfg = json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    reader = os.environ.get('TOKEN_LEITURA', '')
    if not reader:
        raise ValueError('Token em falta')
    private = json.loads(os.environ.get('PROJETOS_PRIVADOS') or '{}')
    if not isinstance(private, dict):
        raise ValueError('Configuração privada inválida')
    for entry in private.values():
        if not isinstance(entry, dict) or not isinstance(entry.get('nome', ''), str):
            raise ValueError('Configuração privada inválida')
        allowed = entry.get('contribuidores', [])
        if allowed != '*' and (not isinstance(allowed, list) or not all(isinstance(v, str) for v in allowed)):
            raise ValueError('Configuração de contribuidores inválida')
    md, svg = build(cfg, private, reader, dt.datetime.now(UTC))
    (ROOT/'profile'/'README.md').write_text(md, encoding='utf-8')
    (ROOT/'profile'/'atividade.svg').write_text(svg, encoding='utf-8')
    print('Estatísticas geradas com sucesso.')


if __name__ == '__main__':
    try:
        main()
    except urllib.error.HTTPError as error:
        print(f'Erro da API do GitHub: HTTP {error.code}. Verifica o acesso e os limites da API.', file=sys.stderr)
        sys.exit(1)
    except Exception:
        # Não imprimir URLs, respostas da API, dados privados ou segredos.
        print('Não foi possível gerar as estatísticas. Verifica a configuração, o token e a ligação.', file=sys.stderr)
        sys.exit(1)
