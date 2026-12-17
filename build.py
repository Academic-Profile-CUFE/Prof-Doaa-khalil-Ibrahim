"""Weekly profile builder. Run without flags for an offline preview."""
import datetime, json, os, re, sys, time, hashlib, html
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote

ORCID='0000-0003-0177-5089'
TODAY=datetime.date.today().isoformat()
CACHE=Path('data.json')
def get(url,headers=None):
    req=Request(url,headers={'Accept':'application/json','User-Agent':'CUFE-AcademicProfile/1.0',**(headers or {})})
    with urlopen(req,timeout=22) as response:
        return json.load(response)

def doi(value):
    s=re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)','',str(value).strip().lower())
    return s if re.fullmatch(r'10\.\d{4,9}/[-a-z0-9._;()/+:]+',s) else ''

# Public ORCID snapshot, 2026-12-14. Used only until the first successful refresh.
INITIAL_ROWS = [(2021, 'journal', '2-s2.0-85116515509', 'Enhancing Thermal Performance And Lifetime Cycles Of Li-Ion Battery In Electric Vehicles'), (2021, 'journal', '2-s2.0-85123891095', 'Multi-objective Sizing of a Standalone Renewable Power System for Offshore Oil and Gas Applications'), (2020, 'journal', '2-s2.0-85099372095', 'A Proposed Passive Islanding Detection Approach for Improving Protection Systems'), (2020, 'journal', '2-s2.0-85092188781', 'Islanding detection using rate of change of zero sequence of second harmonic voltage'), (2019, 'journal', '2-s2.0-85084552974', 'Power management regulation control integrated with demand side management for stand-alone hybrid microgrid considering battery degradation'), (2016, 'journal', '2-s2.0-84971455190', 'Evaluating the energy system in Yemen'), (2014, 'journal', '2-s2.0-84899768385', 'Optimal sizing and economic analysis of different configurations of photovoltaic systems'), (2010, 'journal', '2-s2.0-79956128318', 'Improving Mho and Quadrilateral relays performance during power swings'), (2006, 'conf', '2-s2.0-77749252726', 'A proposed particle swarm optimization technique for solving non-linear economic dispatch problem'), (2005, 'conf', '2-s2.0-28844487057', 'A travelling wave based fault location scheme for aged power cables'), (2005, 'conf', '2-s2.0-27144470273', 'A wavelet-based fault location technique for aged power cables'), (2005, 'conf', '2-s2.0-27144486162', 'An accurate scheme for fault location in combined overhead line with underground power cable'), (2005, 'conf', '2-s2.0-27144535763', 'An PMU double ended fault location scheme for aged power cables')]

def initial_records():
    return {eid:dict(id='D'+hashlib.sha256(eid.encode()).hexdigest()[:9],
        eid=eid, title=html.escape(title), type=kind, year=year, doi='', authors='',
        journal='Conference paper' if kind=='conf' else 'Journal article',
        details=str(year),source='ORCID') for year,kind,eid,title in INITIAL_ROWS}

def orcid(summaries=None, supplemental=None):
    h={'Accept':'application/vnd.orcid+json'}
    if os.getenv('ORCID_TOKEN'):
        h['Authorization']='Bearer '+os.environ['ORCID_TOKEN']
    groups=get('https://pub.orcid.org/v3.0/'+ORCID+'/works',h)['group']
    ids=set()
    for g in groups:
        rows=g.get('work-summary') or []
        refs=[x for item in [g]+rows for x in (item.get('external-ids') or {}).get('external-id',[])
              if x.get('external-id-relationship','self')=='self']
        ds={doi(x.get('external-id-value')) for x in refs if x.get('external-id-type')=='doi'}-{''}
        ids.update(ds)
        if len(ds)>1:continue
        d=next(iter(ds),'')
        eid=next((v for v in (str(x.get('external-id-value','')).strip() for x in refs)
                  if re.fullmatch(r'2-s2[.]0-[0-9]+',v)),'')
        for row in rows:
            p=summary_paper(row,d)
            if not p:continue
            if eid:p['eid']=eid
            if d:
                if summaries is not None:summaries[d]=p
            elif supplemental is not None:
                put=str(row.get('put-code',''))
                k=eid or ('put:'+put if put.isdigit() else 'title:'+str(p['year'])+':'+p['title'])
                p['id']='D'+hashlib.sha256(k.encode()).hexdigest()[:9]
                supplemental[k]=p
            break
    return ids,len(groups)

def summary_paper(row,d):
    kind={'journal-article':'journal','conference-paper':'conf'}.get(row.get('type'))
    title=(((row.get('title') or {}).get('title') or {}).get('value') or '').strip()
    year=str(((row.get('publication-date') or {}).get('year') or {}).get('value',''))
    if not kind or not title or not re.fullmatch(r'(19|20)[0-9]{2}',year):return None
    venue=(row.get('journal-title') or {}).get('value') or ('Conference paper' if kind=='conf' else 'Journal article')
    return dict(id='D'+hashlib.sha256(d.encode()).hexdigest()[:9],doi=d,title=html.escape(title),
                type=kind,year=int(year),authors='',journal=html.escape(venue),details=year,source='ORCID')

def scopus():
    ids=set()
    for start in range(0,500,25):
        query=urlencode(dict(query='AU-ID(59178687300)',view='STANDARD',count=25,start=start))
        page=get('https://api.elsevier.com/content/search/scopus?'+query,
                 {'X-ELS-APIKey':os.environ['ELSEVIER_API_KEY']})['search-results']
        ids.update(doi(x.get('prism:doi')) for x in page['entry'])
        if start+25>=int(page['opensearch:totalResults']): break
    return ids-{''},None

def openalex():
    ids=set()
    for n in range(1,6):
        params={'filter':'author.id:A5051080475','select':'doi','per_page':100,'page':n,'api_key':os.environ['OPENALEX_API_KEY']}
        obj=get('https://api.openalex.org/works?'+urlencode(params))
        ids.update(doi(x['doi']) for x in obj['results'])
        if n*100>=obj['meta']['count']: break
    return ids-{''},None

def scholar():
    obj=get('https://www.searchapi.io/api/v1/search?engine=google_scholar_author&author_id=z8DAB9sAAAAJ&hl=en',
            {'Authorization':'Bearer '+os.environ['SEARCHAPI_KEY']})
    if 'ibrahim' not in obj['author']['name'].lower(): raise ValueError()
    src=obj['cited_by']
    rows={re.sub('[^a-z0-9]','',r[0].lower()):int(str(r[1]).replace(',','')) for r in src['table']['rows']}
    result={k:rows[k] for k in ('citations','hindex','i10index')}
    if min(result.values())<0 or not result['citations']: raise ValueError()
    result['history']={str(int(x['year'])):int(x['cites']) for x in src.get('histogram',[])}
    return result

def crossref(d):
    x=get('https://api.crossref.org/works/'+quote(d,safe=''))['message']
    if doi(x['DOI'])!=d or x['type'] not in ('journal-article','proceedings-article'):return None
    authors=x.get('author',[])
    def matches(a):
        return str(a.get('ORCID','')).endswith(ORCID) or ('ibrahim' in a.get('family','').lower().split() and a.get('given','').lower().startswith('d'))
    if not any(map(matches,authors)):return None
    names=[]
    for a in authors:
        name=html.escape((a.get('given','')+' '+a.get('family',a.get('name',''))).strip())
        if name:names.append('<strong>'+name+'</strong>' if matches(a) else name)
    year=int((x.get('published-print') or x['published'])['date-parts'][0][0])
    title=html.escape(re.sub('<[^>]*>','',x['title'][0]))
    if not title.strip():return None
    kind='conf' if x['type']=='proceedings-article' else 'journal'
    return dict(id='D'+hashlib.sha256(d.encode()).hexdigest()[:9],doi=d,title=title,authors=', '.join(names),
                journal=html.escape((x.get('container-title') or ['Proceedings' if kind=='conf' else 'Journal article'])[0]),
                details=str(year),year=year,type=kind,cites=x.get('is-referenced-by-count'))

def refresh(data):
    dates=data['dates']
    succeeded=False
    summaries={}
    supplemental={}
    for label,fn,key in [('ORCID',orcid,None),('Scopus',scopus,'ELSEVIER_API_KEY'),('OpenAlex',openalex,'OPENALEX_API_KEY'),('Scholar',scholar,'SEARCHAPI_KEY')]:
        if key and not os.getenv(key):continue
        try:
            if label=='Scholar':data['scholar']=fn()
            else:
                ids,total=fn(summaries,supplemental) if label=='ORCID' else fn()
                if not ids and not (label=='ORCID' and supplemental):raise ValueError()
                if label=='ORCID':
                    data['orcid_extra']=supplemental
                    data['orcid_summaries']=summaries
                data['sources'][label]=sorted(ids)
                if total:data['orcid_count']=total
            dates[label]=TODAY
            succeeded=True
            print(label, 'updated', len(ids) if label!='Scholar' else 'author metrics')
        except Exception as e:print('::warning::'+label+' unavailable, keeping cache ('+type(e).__name__+')')
    ids=set().union(*data['sources'].values())-set(data.get('exclude',[]))
    errors=0
    for d in sorted(ids,key=lambda d:data['checked'].get(d,'')):
        if errors>=6:break
        try:
            time.sleep(.55)
            paper=crossref(d)
            if paper:data['works'][d]=paper
            data['checked'][d]=TODAY
            dates['Crossref']=TODAY
        except Exception as exc:
            print('Crossref lookup failed', d, type(exc).__name__)
            errors+=1
    for d in sorted(ids):
        if d not in data['works'] and d in summaries and d in data['sources'].get('Scopus',[]):
            data['works'][d]=summaries[d]
        if d not in data['works']:print('Review manually:',d)
    print('ORCID summaries used:',sum(p.get('source')=='ORCID' for p in data['works'].values()))
    print('Records with DOI in cache:',len(data['works']))
    if errors:print('::warning::Crossref requests failed: '+str(errors))
    if not succeeded:
        raise RuntimeError('No author source refreshed. Check provider access. Previous site retained.')

def build(data):
    out=Path('public')
    out.mkdir(exist_ok=True)
    template=Path('template.html').read_text()
    assert template.count('__DATA__')==1
    # Keep non-DOI records out of Crossref lookups and the DOI cache.
    extras=data.get('orcid_extra')
    if extras is None:
        extras=initial_records() if data.get('dates',{}).get('ORCID')=='2026-12-14' and data.get('orcid_count')==103 else {}
    works=dict(data['works'])
    for d,p in data.get('orcid_summaries',{}).items():
        if d in data.get('sources',{}).get('ORCID',[]):
            works.setdefault(d,p)
    data={**data,'works':works,'orcid_extra':extras}
    data.pop('orcid_summaries',None)
    payload=json.dumps(data,ensure_ascii=True).replace('<',r'\u003c')
    (out/'index.html').write_text(template.replace('__DATA__',payload))

if __name__=='__main__':
    data=json.loads(CACHE.read_text())
    if not data.get('works') and not data.get('dates') and Path('baseline.json').exists():
        data={**json.loads(Path('baseline.json').read_text()),'exclude':data.get('exclude',[])}
    live='--refresh' in sys.argv
    if live:refresh(data)
    build(data)
    if live:CACHE.write_text(json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
