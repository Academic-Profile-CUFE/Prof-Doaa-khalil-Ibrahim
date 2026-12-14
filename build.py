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

def orcid(summaries=None):
    h={'Accept':'application/vnd.orcid+json'}
    if os.getenv('ORCID_TOKEN'):
        h['Authorization']='Bearer '+os.environ['ORCID_TOKEN']
    groups=get('https://pub.orcid.org/v3.0/'+ORCID+'/works',h)['group']
    ids=set()
    for g in groups:
        group_ids=set()
        for x in (g.get('external-ids') or {}).get('external-id',[]):
            if x['external-id-type']=='doi' and x.get('external-id-relationship')=='self':
                group_ids.add(doi(x['external-id-value']))
        group_ids.discard('')
        ids.update(group_ids)
        if summaries is not None and len(group_ids)==1:
            d=next(iter(group_ids))
            for row in g.get('work-summary',[]):
                paper=summary_paper(row,d)
                if paper:
                    summaries[d]=paper
                    break
    return ids-{''},len(groups)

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
    for label,fn,key in [('ORCID',orcid,None),('Scopus',scopus,'ELSEVIER_API_KEY'),('OpenAlex',openalex,'OPENALEX_API_KEY'),('Scholar',scholar,'SEARCHAPI_KEY')]:
        if key and not os.getenv(key):continue
        try:
            if label=='Scholar':data['scholar']=fn()
            else:
                ids,total=fn(summaries) if label=='ORCID' else fn()
                if not ids:raise ValueError()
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
