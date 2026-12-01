import datetime as dt
import importlib.util
import pathlib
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
        repos = [repo('Publico'), repo('Segredo', True), repo('Fork', fork=True), repo('.github'), repo('Arquivado', archived=True)]
        def result(r, reader, full=True):
            n = {'Publico': 2, 'Segredo': 1, 'Fork': 3}[r['name']]
            stamp = now-dt.timedelta(hours=n)
            authors = {('github','1'): 'alice', ('github','2'): 'bob'}
            if r['private']:
                authors = {('github','3'): 'private-dev', ('github','4'): 'hidden-dev', ('email','privado@example.com'): ''}
            commits = {'shared': (stamp, None), r['name']: (stamp, None)} if full else {}
            return dict(stamp=stamp, sha='a'*40, authors=authors if full else {}, commits=commits)
        def count(r, sha, token):
            return {'Publico':100, 'Segredo':250, 'Fork':999}[r['name']]
        with patch.object(stats,'pages', return_value=iter(repos)), patch.object(stats,'scan',side_effect=result), patch.object(stats,'count_code',side_effect=count), patch.object(stats,'api',return_value=({'Java':50},'')):
            md, svg = stats.build({'excluir':[],'sobre':'Texto'}, {'Segredo':{'nome':'Projeto A','contribuidores':['private-dev']}}, 'token', now)
        self.assertIn('| **3** | **2** | **1** |', md)
        self.assertIn('| **3** | **3** | **2** | **5** | **350** |', md)
        self.assertIn('| Projeto A | Privado | 01/12/2026 11:00 | 2 | 250 |', md)
        self.assertIn('| [Fork](https://github.com/lusiadascraft/Fork) (fork) | Público |', md)
        self.assertIn('| 2 | 999 |', md)
        self.assertIn('private-dev', md)
        for secret in ['Segredo','hidden-dev','privado@example.com','Arquivado']:
            self.assertNotIn(secret, md)
        self.assertLess(md.index('| Projeto A |'), md.index('| [Publico]'))
        ET.fromstring(svg)
    def test_contribuidores_privados(self):
        r={'private':True,'name':'Privado'}
        data={'authors':{('github','1'):'ana', ('github','2'):'rui', ('email','a@b'):''}}
        self.assertNotIn('ana',stats.contributor_text(r,data,{}))
        result=stats.contributor_text(r,data,{'Privado':{'contribuidores':'*'}})
        self.assertIn('ana',result); self.assertIn('rui',result); self.assertNotIn('a@b',result)
        self.assertIn('**3**',result)
    def test_sem_codigo(self):
        self.assertEqual(stats.count_code({}, None, ''), 0)
    def test_cloc(self):
        with patch.object(stats.subprocess,'run') as run:
            run.return_value.stdout=b'{"SUM":{"code":123,"comment":30,"blank":20}}'
            result=stats.count_code({'full_name':'lusiadascraft/test'}, 'a'*40, 'secret')
            self.assertEqual(result,123)
            self.assertEqual(run.call_count,4)
            self.assertIn('GIT_CONFIG_VALUE_0',run.call_args_list[1].kwargs['env'])
            self.assertNotIn('GIT_CONFIG_VALUE_0',run.call_args_list[3].kwargs['env'])
    def test_svg(self):
        day=dt.date(2026,12,1)
        root=ET.fromstring(stats.graph({day:3},day))
        self.assertTrue(root.tag.endswith('svg'))
        self.assertIn('2026-12-01: 3 commits',ET.tostring(root,encoding='unicode'))
if __name__=='__main__': unittest.main()
