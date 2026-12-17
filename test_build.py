import unittest
from unittest.mock import patch
import build as b

class Tests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(b.doi('https://doi.org/10.1234/ABC'),'10.1234/abc')
        self.assertFalse(b.doi('10.1234/"><script>'))
    def test_orcid(self):
        ids=[{'external-id-type':'doi','external-id-value':'10.1234/'+r,'external-id-relationship':r} for r in ['self','part-of']]
        with patch('build.get',return_value={'group':[{'external-ids':{'external-id':ids}}]}):
            self.assertEqual(b.orcid(),({'10.1234/self'},1))
    def test_scholar(self):
        with patch.dict(b.os.environ,SEARCHAPI_KEY='test'),patch('build.get',return_value={'author':{'name':'D Ibrahim'},'cited_by':{'table':{'rows':[['Citations','1,000'],['h-index','8'],['i10-index','7']]}}}):
            self.assertEqual(b.scholar()['citations'],1000)
    def test_cache(self):
        data={'dates':{},'sources':{},'works':{'old':{}},'checked':{}}
        with patch.dict(b.os.environ,{},clear=True),patch('build.get',side_effect=TimeoutError),self.assertRaises(RuntimeError):
            b.refresh(data)
        self.assertIn('old',data['works'])
    def test_author(self):
        x={'DOI':'10.1234/abc','type':'journal-article','author':[{'family':'Smith','given':'A'}]}
        with patch('build.get',return_value={'message':x}):
            self.assertIsNone(b.crossref(x['DOI']))
            x.update(author=[{'family':'Ibrahim','given':'Doaa'}],title=['Sample & data'],published={'date-parts':[[2025]]})
            self.assertEqual(b.crossref(x['DOI'])['title'],'Sample &amp; data')
    def test_fallback(self):
        d='10.1234/example'
        row={'type':'journal-article','title':{'title':{'value':'A & B'}},'publication-date':{'year':{'value':'2024'}}}
        obj={'group':[{'external-ids':{'external-id':[{'external-id-type':'doi','external-id-value':d,'external-id-relationship':'self'}]},'work-summary':[row]}]}
        data={'sources':{'Scopus':[d]},'dates':{},'works':{},'checked':{}}
        with patch.dict(b.os.environ,{},clear=True),patch('build.get',return_value=obj),patch('build.crossref',return_value=None),patch('build.time.sleep'):
            b.refresh(data)
            self.assertEqual(data['works'][d]['title'],'A &amp; B')
            self.assertFalse(data['works'][d]['authors'])
            data['works'][d]={'title':'Kept'}
            b.refresh(data)
            self.assertEqual(data['works'][d]['title'],'Kept')
    def test_missing_year(self):
        self.assertIsNone(b.summary_paper({'type':'journal-article'},'10.1234/example'))
    def test_eid_promotion(self):
        row={'title':{'title':{'value':'Sample'}},'publication-date':{'year':{'value':'2021'}},'type':'journal-article','put-code':42}
        refs=[{'external-id-type':'eid','external-id-value':'2-s2.0-123','external-id-relationship':'self'}]
        group={'work-summary':[row],'external-ids':{'external-id':refs}}
        data=dict(works={},checked={},dates={},sources={})
        with patch.dict(b.os.environ,{},clear=True),patch('build.get',return_value={'group':[group]}),patch('build.crossref',return_value=None),patch('build.time.sleep'):
            b.refresh(data)
            self.assertEqual(list(data['orcid_extra']),['2-s2.0-123'])
            refs.append({'external-id-type':'doi','external-id-value':'10.1234/abc','external-id-relationship':'self'})
            b.refresh(data)
            self.assertEqual(data['orcid_extra'],{})
            self.assertEqual(data['orcid_summaries']['10.1234/abc']['title'],'Sample')
    def test_no_eid(self):
        row={'title':{'title':{'value':'Test'}},'publication-date':{'year':{'value':'2021'}},'type':'conference-paper','put-code':42}
        g={'work-summary':[row]}
        extra={}
        with patch('build.get',return_value={'group':[g,g]}):
            b.orcid({},extra)
            self.assertEqual(list(extra),['put:42'])
            self.assertEqual(extra['put:42']['type'],'conf')
