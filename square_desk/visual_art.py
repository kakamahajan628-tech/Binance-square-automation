"""Bundled editorial artwork; no generation API or database image bytes."""
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,io,json,math,re,textwrap
from PIL import Image,ImageDraw,ImageEnhance
from .models import digest
from .visual_design import FONT_PACK

VERSION='editorial-art-v32-1'
MIX_VERSION='mixed-visuals-v32-1'
ROOT=Path(__file__).with_name('visual_assets')
CONFIRMED={'published','paper_published'}
COUNTED=CONFIRMED|{'approved','queued','chart_rendering','uploading_image','preparing_media','sending','uncertain'}

# Fooocus-inspired mood & color presets (zero external API / zero DB egress)
STYLE_PRESETS={
    'gold_editorial':{
        'accent':'#F0B90B','bg_top':'#0C1322','bg_bot':'#060910',
        'badge':'TRADER INSIGHT','badge_bg':'#162033','sharpness':1.15,'contrast':1.08,'color':1.06,
    },
    'bull_breakout':{
        'accent':'#00D98B','bg_top':'#091B18','bg_bot':'#050B0A',
        'badge':'MOMENTUM WATCH','badge_bg':'#0E2620','sharpness':1.18,'contrast':1.10,'color':1.08,
    },
    'bear_risk':{
        'accent':'#FF4D6A','bg_top':'#1E0D14','bg_bot':'#090507',
        'badge':'RISK ALERT','badge_bg':'#291119','sharpness':1.18,'contrast':1.12,'color':1.05,
    },
    'deep_insight':{
        'accent':'#38BDF8','bg_top':'#0A1626','bg_bot':'#050911',
        'badge':'MARKET MECHANIC','badge_bg':'#0F2136','sharpness':1.15,'contrast':1.08,'color':1.06,
    },
}

# AI-Illustrator-inspired crypto topic -> bundled visual metaphor boost map
CRYPTO_THEME_BOOST=(
    (r'\b(?:fakeout|sweep|wick|trap|liquidation|stop[- ]hunt|bull trap|bear trap)\b',
     ('iceberg','unfinished-bridge','safety-rope','domino-shield','large-shadow')),
    (r'\b(?:fomo|panic|chase|chasing|greed|fear|revenge|emotion|impatient|impulse)\b',
     ('pause-timer','anchor-magnet','quiet-bell','own-compass','decision-maze')),
    (r'\b(?:volume|spike|surge|momentum|vol|ignition|breakout|expansion)\b',
     ('kettle','gears','prism','telescope','lighthouse')),
    (r'\b(?:peer|compare|leader|laggard|rotate|rotation|watchlist|relative)\b',
     ('two-lenses','different-jars','clear-blocks','camera-context')),
    (r'\b(?:support|resistance|retest|structure|range|level|flip|invalidat)\b',
     ('stone-arch','branching-paths','checklist','evidence-puzzle','visible-repair')),
    (r'\b(?:risk|sizing|drawdown|protect|position|capital|stop|r:r)\b',
     ('umbrella','coin-segments','safety-rope','domino-shield','hourglass')),
)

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
    phase=(datetime.fromisoformat(day).date().toordinal()%2)*50
    return ((ordinal+1)*percent+phase)//100 > (ordinal*percent+phase)//100

def target_count(total,percent,day):
    phase=(datetime.fromisoformat(day).date().toordinal()%2)*50
    return (total*percent+phase)//100

def _pick_mood(draft,event,title,body):
    changes=event.get('changes') or {}
    c24=changes.get('24h')
    c1=changes.get('1h')
    style=(draft.get('editorial_brief') or {}).get('style') or draft.get('style') or ''
    text=(title+' '+body[:400]).lower()
    if style in ('risk_clinic',) or re.search(r'\b(?:warning|trap|fakeout|hack|delist|liquidation|danger|panic|crash|dump|sweep)\b',text):
        return 'bear_risk'
    if isinstance(c24,(int,float)) and math.isfinite(c24) and c24<=-4.0:
        return 'bear_risk'
    if isinstance(c1,(int,float)) and math.isfinite(c1) and c1<=-1.8:
        return 'bear_risk'
    if (isinstance(c24,(int,float)) and math.isfinite(c24) and c24>=4.0) or (isinstance(c1,(int,float)) and math.isfinite(c1) and c1>=1.5):
        return 'bull_breakout'
    if style in ('crypto_exploration','multi_coin','myth_qa'):
        return 'deep_insight'
    return 'gold_editorial'

def _topic_boost(asset_id,text):
    bonus=0
    for pattern,ids in CRYPTO_THEME_BOOST:
        if asset_id in ids and re.search(pattern,text,re.I):
            bonus+=3
    return bonus

def choose(settings,store,draft,ident,day,chart_context):
    percent=settings.illustration_share_percent
    if not percent:return chart_context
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
    combined_text=f'{topic} {title} {body[:600]}'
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
        score+=_topic_boost(asset['id'],combined_text)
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
    mood=_pick_mood(draft,event,title,body)
    changes=event.get('changes') or {}
    c24=changes.get('24h')
    marker.update(kind='illustration',asset_id=asset['id'],mood=mood)
    ctx={'renderer':VERSION,'asset_id':asset['id'],'asset_sha256':asset['sha256'],
        'title':title,'symbol':event.get('symbol',''),'concept_id':concept_id,
        'meaning':asset['meaning'],'caption':draft.get('body','').split('\n\n',1)[0][:800],
        'layout':int(seed[:2],16)%3,'font_pack':FONT_PACK,'mood':mood}
    if isinstance(c24,(int,float)) and math.isfinite(c24):
        ctx['change_24h']=round(float(c24),2)
    return ctx


def _polish_artwork(img,preset):
    img=ImageEnhance.Contrast(img).enhance(preset.get('contrast',1.08))
    img=ImageEnhance.Color(img).enhance(preset.get('color',1.06))
    img=ImageEnhance.Sharpness(img).enhance(preset.get('sharpness',1.15))
    return img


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

    mood=context.get('mood','gold_editorial')
    preset=STYLE_PRESETS.get(mood,STYLE_PRESETS['gold_editorial'])
    accent=preset['accent']; up='#00D98B'; down='#FF4D6A'; sec='#38BDF8'
    line='#223047'; panel='#111824'; ink='#F8FAFC'; muted='#94A3B8'

    c=Canvas(palette=('#080C14',panel,line,up,down,accent,sec))
    glow_x=1120 if context.get('layout',0)!=0 else 320
    c.image=gradient_bg(1440,900,preset['bg_top'],preset['bg_bot'],accent,glow_center=(glow_x,170),glow_radius=650)
    c.d=ImageDraw.Draw(c.image)
    c.d.rectangle((0,0,1440,8),fill=accent)

    layout=context.get('layout',0)
    right=(layout!=0)
    art_card=(820,84,1388,780) if right else (52,84,620,780)
    tx=56 if right else 670
    tw=716

    # Framed dark artwork container with mood-matched accent border
    c.card(art_card,fill='#141D2E',outline=accent if mood in ('bear_risk','bull_breakout') else line)
    with Image.open(io.BytesIO(data)) as original:
        if original.format!='PNG' or original.width>800 or original.height>900:
            raise ValueError('Bundled artwork format invalid')
        x0,y0,x1,y1=art_card
        pad=24
        art=ImageOps.contain(original.convert('RGB'),(x1-x0-pad*2,y1-y0-pad*2),Image.Resampling.LANCZOS)
        art=_polish_artwork(art,preset)
        mask=Image.new('L',art.size,0)
        ImageDraw.Draw(mask).rounded_rectangle((0,0,art.width,art.height),radius=18,fill=255)
        ax,ay=x0+(x1-x0-art.width)//2,y0+(y1-y0-art.height)//2
        c.image.paste(art,(ax,ay),mask)
        art.close()
    c.d=ImageDraw.Draw(c.image)

    # Top row: $SYMBOL + Mood Badge + optional 24H Move Pill
    t_str='$'+symbol
    c.text(tx,84,t_str,52,ink,'bold')
    t_w=int(c.d.textlength(t_str,font=load_font(52,'bold')))
    badge=preset['badge']
    b_w=int(c.d.textlength(badge,font=load_font(18,'bold')))+32
    bx=tx+t_w+20
    c.d.rounded_rectangle((bx,96,bx+b_w,132),radius=10,fill=preset['badge_bg'],outline=accent,width=2)
    c.text(bx+16,104,badge,18,accent,'bold')

    c24=context.get('change_24h')
    if c24 is None:
        c24=metrics.get('change_24h')
    if isinstance(c24,(int,float)) and math.isfinite(c24):
        sign='+' if c24>0 else ''
        m_txt=f'24H {sign}{c24:.1f}%'
        m_col=up if c24>=0 else down
        m_w=int(c.d.textlength(m_txt,font=load_font(18,'bold')))+28
        mx=bx+b_w+14
        if mx+m_w<=tx+tw:
            c.d.rounded_rectangle((mx,96,mx+m_w,132),radius=10,fill='#101827',outline=m_col,width=2)
            c.text(mx+14,104,m_txt,18,m_col,'bold')

    # Clean Title (strip duplicate $SYMBOL prefix)
    title=re.sub(r'^\$?'+re.escape(symbol)+r'\s*[:\-]\s*','',str(context.get('title','')),flags=re.I).strip() or 'Key Market Lesson'
    end_y=c.wrap(tx,172,title,tw,44,4,ink,'bold')

    # Crisp takeaway caption (strip any accidental markdown symbols)
    caption=str(context.get('caption') or context.get('meaning','Read the chart before reacting to the noise.')).strip()
    caption=caption.replace('**','').replace('__','').replace('\u2014','. ')
    if caption.casefold()==title.casefold():
        caption='Focus on key levels, volume, and clear risk rules.'
    c.wrap(tx,max(360,end_y+26),caption,tw,25,4,muted)

    # 2 Clean Live KPI Pills
    rv=metrics.get('relative_volume')
    rv_txt=f'{float(rv):.1f}x' if type(rv) in (float,int) and math.isfinite(rv) else 'N/A'
    price_col=down if mood=='bear_risk' else up
    c.card((tx,644,tx+340,740),fill=panel,outline=price_col)
    c.text(tx+20,660,'PRICE NOW',15,muted,'bold')
    c.text(tx+20,688,fmt_price(metrics.get('price')),30,price_col,'mono')

    c.card((tx+366,644,tx+706,740),fill=panel,outline=accent if type(rv) in (float,int) and rv>=2 else line)
    c.text(tx+386,660,'TRADING VOLUME',15,muted,'bold')
    c.text(tx+386,688,rv_txt,30,accent if type(rv) in (float,int) and rv>=2 else ink,'mono')

    c.text(52,838,f'{snapshot.source} spot · ${symbol}/{snapshot.quote} · visual concept card',19,muted)
    return save(c.image,directory,colors=256)
