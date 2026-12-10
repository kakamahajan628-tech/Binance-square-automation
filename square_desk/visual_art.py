"""Bundled editorial artwork; no generation API or database image bytes."""
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,io,json,math,re,textwrap
from PIL import Image,ImageDraw
from .models import digest
from .visual_design import FONT_PACK

VERSION='editorial-art-v32-1'
MIX_VERSION='mixed-visuals-v32-1'
ROOT=Path(__file__).with_name('visual_assets')
CONFIRMED={'published','paper_published'}
COUNTED=CONFIRMED|{'approved','queued','chart_rendering','uploading_image','preparing_media','sending','uncertain'}

@lru_cache(maxsize=1)
def catalog():
    value=json.loads((ROOT/'catalog.json').read_text(encoding='utf-8'))
    if value.get('version')!=VERSION:raise ValueError('Artwork catalog version unavailable')
    return tuple(value['assets'])

def source(asset_id,expected):
    if not isinstance(asset_id,str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,40}',asset_id):
        raise ValueError('Artwork identifier invalid')
    path=ROOT/(asset_id+'.png')
    if path.is_symlink() or path.resolve().parent!=ROOT.resolve() or not path.is_file() or path.stat().st_size>250000:
        raise ValueError('Bundled artwork unavailable')
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Bundled artwork changed')
    return data

def day_rows(store,day,timezone):
    start=datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(timezone)).timestamp()
    result=[]
    for row in store.list('draft',list(COUNTED),since=start-2*86400,limit=1000):
        p=row['payload']
        if p.get('source')=='telegram_manual' or p.get('campaign_id'):continue
        mix=p.get('visual_mix') or {}
        if row['status'] in CONFIRMED or row['status'] in ('sending','uncertain','preparing_media'):
            at=p.get('submitted_at',row['updated'])
            if not start<=at<start+86400:continue
        elif not ((mix.get('day')==day or start<=row['created']<start+86400) and (p.get('image') or mix)):
            continue
        result.append(row)
    return result

def statistics(store,day,timezone):
    rows=day_rows(store,day,timezone)
    confirmed=[r for r in rows if r['status'] in CONFIRMED]
    is_art=lambda r:r['payload'].get('visual_mix',{}).get('kind')=='illustration'
    return {'day':day,'confirmed_posts':len(confirmed),'confirmed_illustrations':sum(map(is_art,confirmed)),
        'counted_posts_and_pending':len(rows),'counted_illustrations_and_pending':sum(map(is_art,rows))}

def art_slot(ordinal,percent,day):
    # Alternate the half-slot phase by day: a complete 50-slot day gets 17 or 18
    # illustration opportunities at 35%, without a catch-up burst after rollout.
    phase=(datetime.fromisoformat(day).date().toordinal()%2)*50
    return ((ordinal+1)*percent+phase)//100 > (ordinal*percent+phase)//100

def target_count(total,percent,day):
    phase=(datetime.fromisoformat(day).date().toordinal()%2)*50
    return (total*percent+phase)//100

def choose(settings,store,draft,ident,day,chart_context):
    percent=settings.illustration_share_percent
    if not percent:return chart_context
    # Approved missing files recover via image_recipe instead of selecting again.
    rows=[r for r in day_rows(store,day,settings.timezone) if r['id']!=ident]
    ordinal=len(rows);concept=draft.get('editorial_concept') or {}
    marker={'version':MIX_VERSION,'day':day,'kind':'chart','slot':ordinal,'target_percent':percent}
    draft['visual_mix']=marker
    event=draft.get('event') or {}
    used=sum(r['payload'].get('visual_mix',{}).get('kind')=='illustration' for r in rows)
    recent=max(rows,key=lambda r:r['payload'].get('submitted_at',r['updated']),default=None)
    need=used<target_count(ordinal+1,percent,day)
    if percent<=50 and recent and recent['payload'].get('visual_mix',{}).get('kind')=='illustration':need=False
    if (draft.get('source')=='telegram_manual' or draft.get('campaign_id')
        or draft.get('risk')=='high' or event.get('category') in ('setup','shock')
        or not need):
        return chart_context
    title=draft.get('title','');topic=concept.get('topic','');body=draft.get('body','')[:1400]
    suffix=draft.get('presentation_suffix')
    if suffix and body.endswith(suffix):body=body[:-len(suffix)]
    candidates=[]
    verified_all=[]
    family=concept.get('family')
    min_score=4 if concept else 1
    for asset in catalog():
        try:source(asset['id'],asset['sha256'])
        except (OSError,ValueError):continue
        verified_all.append(asset)
        if family and family not in asset['families']:continue
        pattern=asset['pattern']
        score=sum(weight*len(re.findall(pattern,text,re.I)) for text,weight in ((topic,5),(title,3),(body,1)))
        if score<min_score:continue
        candidates.append((score,asset))
    if candidates:
        top=max(score for score,_ in candidates)
        candidates=[a for score,a in candidates if score>=max(min_score,top*.6)]
    elif not concept and verified_all:
        candidates=verified_all
    else:
        return chart_context
    counts=Counter(r['payload'].get('visual_mix',{}).get('asset_id') for r in rows)
    latest=next((r['payload'].get('visual_mix',{}).get('asset_id') for r in rows
        if r['payload'].get('visual_mix',{}).get('asset_id')),None)
    if len(candidates)>1:candidates=[a for a in candidates if a['id']!=latest] or candidates
    concept_id=concept.get('id') or 'content_mix'
    seed=digest([day,event.get('event_key'),concept_id,ordinal])
    asset=min(candidates,key=lambda a:(counts[a['id']],digest([seed,a['id']])))
    marker.update(kind='illustration',asset_id=asset['id'])
    return {'renderer':VERSION,'asset_id':asset['id'],'asset_sha256':asset['sha256'],
        'title':title,'symbol':event.get('symbol',''),'concept_id':concept_id,
        'meaning':asset['meaning'],'caption':draft.get('body','').split('\n\n',1)[0][:800],
        'layout':int(seed[:2],16)%3,'font_pack':FONT_PACK}


def render(snapshot,metrics,directory,*,context):
    from PIL import ImageOps
    from .visual_design import Canvas,font as load_font,save
    from .institutional_v32 import fmt_price,gradient_bg
    if context.get('renderer')!=VERSION or context.get('font_pack')!=FONT_PACK:
        raise ValueError('Artwork resources unavailable')
    if type(context.get('layout',0)) is not int or context.get('layout',0) not in (0,1,2):
        raise ValueError('Artwork layout invalid')
    data=source(context.get('asset_id'),context.get('asset_sha256'))
    symbol=context.get('symbol','')
    if symbol!=snapshot.symbol or not re.fullmatch(r'[A-Z0-9]{2,12}',symbol):
        raise ValueError('Artwork asset mismatch')

    accent='#F0B90B'; up='#00D98B'; sec='#38BDF8'; line='#223047'; panel='#111824'; ink='#F8FAFC'; muted='#94A3B8'
    c=Canvas(palette=('#080C14',panel,line,up,'#FF4D6A',accent,sec))
    c.image=gradient_bg(1440,900,'#0C1322','#060910',accent,glow_center=(1120,160),glow_radius=620)
    c.d=ImageDraw.Draw(c.image)
    c.d.rectangle((0,0,1440,6),fill=accent)

    layout=context.get('layout',0)
    right=(layout!=0)
    art_card=(820,84,1388,780) if right else (52,84,620,780)
    tx=56 if right else 670
    tw=716

    # Framed dark artwork container with rounded corners
    c.card(art_card,fill='#141D2E',outline=line)
    with Image.open(io.BytesIO(data)) as original:
        if original.format!='PNG' or original.width>800 or original.height>900:
            raise ValueError('Bundled artwork format invalid')
        x0,y0,x1,y1=art_card
        pad=26
        art=ImageOps.contain(original.convert('RGB'),(x1-x0-pad*2,y1-y0-pad*2),Image.Resampling.LANCZOS)
        # Apply rounded mask to artwork so it sits cleanly inside dark card
        mask=Image.new('L',art.size,0)
        ImageDraw.Draw(mask).rounded_rectangle((0,0,art.width,art.height),radius=18,fill=255)
        c.image.paste(art,(x0+(x1-x0-art.width)//2,y0+(y1-y0-art.height)//2),mask)
        art.close()
    c.d=ImageDraw.Draw(c.image)

    # Top badge: $SYMBOL + TRADER INSIGHT pill
    t_str='$'+symbol
    c.text(tx,84,t_str,52,ink,'bold')
    t_w=int(c.d.textlength(t_str,font=load_font(52,'bold')))
    badge='TRADER INSIGHT'
    b_w=int(c.d.textlength(badge,font=load_font(18,'bold')))+32
    c.d.rounded_rectangle((tx+t_w+20,96,tx+t_w+20+b_w,132),radius=10,fill='#162033',outline=accent,width=2)
    c.text(tx+t_w+36,104,badge,18,accent,'bold')

    # Clean Title (strip duplicate $SYMBOL prefix)
    title=re.sub(r'^\$?'+re.escape(symbol)+r'\s*[:\-]\s*','',str(context.get('title','')),flags=re.I).strip() or 'Key Market Lesson'
    end_y=c.wrap(tx,172,title,tw,44,4,ink,'bold')

    # Crisp takeaway caption
    caption=str(context.get('caption') or context.get('meaning','Read the chart before reacting to the noise.')).strip()
    if caption.casefold()==title.casefold():
        caption='Focus on key levels, volume, and clear risk rules.'
    c.wrap(tx,max(360,end_y+26),caption,tw,25,4,muted)

    # 2 Clean Live KPI Pills (no ugly .6g scientific notation!)
    rv=metrics.get('relative_volume')
    rv_txt=f'{float(rv):.1f}x' if type(rv) in (float,int) and math.isfinite(rv) else 'N/A'
    c.card((tx,644,tx+340,740),fill=panel,outline=up)
    c.text(tx+20,660,'PRICE NOW',15,muted,'bold')
    c.text(tx+20,688,fmt_price(metrics.get('price')),30,up,'mono')

    c.card((tx+366,644,tx+706,740),fill=panel,outline=accent if type(rv) in (float,int) and rv>=2 else line)
    c.text(tx+386,660,'TRADING VOLUME',15,muted,'bold')
    c.text(tx+386,688,rv_txt,30,accent if type(rv) in (float,int) and rv>=2 else ink,'mono')

    c.text(52,838,f'{snapshot.source} spot · ${symbol}/{snapshot.quote} · visual concept card',19,muted)
    return save(c.image,directory,colors=256)
