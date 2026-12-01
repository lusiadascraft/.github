import collections
import datetime as dt
import importlib.util
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

spec = importlib.util.spec_from_file_location('stats', pathlib.Path(__file__).resolve().parents[1]/'scripts'/'atualizar.py')
stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stats)

class EstatisticasTests(unittest.TestCase):
    def test_painel(self):
        now = dt.datetime(2026, 12, 1, 12, tzinfo=stats.UTC)
        def repo(name, private=False, fork=False, archived=False):
            return dict(name=name, full_name='lusiadascraft/'+name, private=private, fork=fork, archived=archived, disabled=False, default_branch='main')
        repos = [repo('Publico'), repo('ProjetoInterno', True), repo('Fork', fork=True), repo('.github'), repo('Arquivado', archived=True)]
        def result(r, reader, full=True):
            stamp = now-dt.timedelta(hours={'Publico': 2, 'ProjetoInterno': 1, 'Fork': 3}[r['name']])
            authors = {('github','1'): 'alice', ('github','2'): 'bob'}
            if r['private']:
                authors = {('github','3'): 'dev-a', ('github','4'): 'dev-b', ('email','privado@example.com'): ''}
            commits = {'shared': (stamp, None), r['name']: (stamp, None)} if full else {}
            return dict(stamp=stamp, sha='a'*40, authors=authors if full else {}, commits=commits)
        def count(r, sha, token):
            return {'Publico':100, 'ProjetoInterno':250, 'Fork':999}[r['name']]
        with patch.object(stats,'pages', return_value=iter(repos)), patch.object(stats,'scan',side_effect=result), patch.object(stats,'count_code',side_effect=count), patch.object(stats,'api',return_value=({'Java':50,'Kotlin':25},'')):
            md, svg, langs, metrics = stats.build({'excluir':[],'sobre':'Texto'}, 'token', now)
        self.assertIn('Linhas totais: 350', md)
        self.assertIn('Total de commits: 3', md)
        self.assertIn('| **ProjetoInterno** | 01/12/2026 11:00 | 2 | 250 |', md)
        self.assertIn('[Fork](https://github.com/lusiadascraft/Fork)', md)
        self.assertIn('| 2 | 999 |', md)
        for name in ['dev-a','dev-b','linguagens.svg','estatisticas.svg','atividade.svg']:
            self.assertIn(name, md)
        for unwanted in ['privado@example.com','Arquivado','Visibilidade','não identificado','Projeto privado 1','Estatísticas dos repositórios autorizados']:
            self.assertNotIn(unwanted, md)
        self.assertLess(md.index('| **ProjetoInterno** |'), md.index('| **[Publico]'))
        for image in [svg, langs, metrics]:
            ET.fromstring(image)
        self.assertIn('#0d1117', svg)
        self.assertIn('clip-path="url(#bar)"', langs)
        self.assertIn('66,7%', langs)
    def test_contribuidores(self):
        data={'authors':{('github','1'):'ana', ('github','2'):'rui', ('email','a@b'):''}}
        result=stats.contributor_text({'private':True},data)
        self.assertIn('ana',result); self.assertIn('rui',result); self.assertNotIn('a@b',result)
        self.assertIn('**3**',result)
        self.assertEqual(stats.contributor_text({}, {'authors':{('email','a@b'):''}}),'**1**')
    def test_sem_codigo(self):
        self.assertEqual(stats.count_code({}, None, ''), 0)
    def test_linhas(self):
        for data, expected in [(b'',0),(b'a\n\n# comment\n',3),(b'a\r\nb\r\nc',3),(b'a\rb',2),(b'\n',1),(b'a',1),(b'\x00\x01\n',0),('olá\n\n'.encode('utf-16'),2),('olá\n'.encode('cp1252'),1)]:
            self.assertEqual(stats.physical_lines(data),expected)
    def test_git_real(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)
            def git(*args):
                return subprocess.check_output(['git',*args],cwd=d,stderr=subprocess.DEVNULL).decode().strip()
            git('init','-q')
            git('config','user.name','Teste'); git('config','user.email','teste@example.invalid')
            (p/'a.txt').write_bytes(b'a\n\n# comment\n')
            (p/'b.txt').write_bytes(b'a\n\n# comment\n')
            (p/'binary').write_bytes(b'\x00\x01\n')
            (p/'vendor').mkdir(); (p/'vendor'/'config.yml').write_bytes(b'a: b\n')
            (p/'link').symlink_to('a.txt')
            git('add','.'); git('commit','-qm','teste'); sha=git('rev-parse','HEAD')
            real_run=subprocess.run
            def local_fetch(args, **kw):
                if args[:2]==['git','fetch']:
                    args=[*args[:-2],d,args[-1]]
                return real_run(args,**kw)
            with patch.object(stats.subprocess,'run',side_effect=local_fetch):
                self.assertEqual(stats.count_code({'full_name':'lusiadascraft/test'},sha,'fake-token'),7)
    def test_svg(self):
        day=dt.date(2026,12,1)
        root=ET.fromstring(stats.graph({day:3},day))
        self.assertTrue(root.tag.endswith('svg'))
        self.assertIn('2026-12-01: 3 commits',ET.tostring(root,encoding='unicode'))
        ET.fromstring(stats.language_graph(collections.Counter()))
        ET.fromstring(stats.language_graph(collections.Counter({'Java':100000,'Other':1})))
if __name__=='__main__': unittest.main()
