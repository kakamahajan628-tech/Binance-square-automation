"""Content presentation only. No scheduling, network, publishing or image work."""
from collections import deque
import re
from .models import digest, stamp, utc

REVISION = '2026-10-06-content-mix-1'
DISCLAIMER = 'Not financial advice · DYOR.'
# Zero-egress RAM ring buffer of recently formatted titles to avoid repeating hooks/angles.
_RECENT_TITLES = deque(maxlen=10)

CYCLE = ('market_detective', 'meme_learn', 'multi_coin', 'myth_qa', 'psychology',
         'market_detective', 'meme_learn', 'risk_clinic', 'multi_coin', 'market_detective',
         'meme_learn', 'myth_qa', 'multi_coin', 'psychology', 'market_detective',
         'meme_learn', 'risk_clinic', 'crypto_exploration', 'multi_coin', 'market_detective')

LAYOUTS = (
    'Write in 3 short conversational trader paragraphs with NO section headings at all. Tell it like a quick live market story: connect each observation to WHY it matters for traders right now instead of listing dry points. Plain human English, zero bold (**), zero hashes (#), zero em dashes.',
    'Use exactly 2 short, abbreviated plain-text headings (2 words max, e.g. Key Levels, Flip Trigger) on separate lines with 1-2 tight lines under each. Explain WHY the level or volume reaction matters, not just what it is. Zero markdown bold (**), zero hashes (#), zero em dashes.',
    'Open with one sharp contrarian 1-line take, then 2 ultra-short bullet lines explaining WHY the live tape supports it, then 1 clean takeaway sentence. No headings, zero bold (**), zero hashes (#), zero em dashes.',
    'Use 2 compact plain-text headings (2 words max, e.g. Tape Read, Risk Rule) with crisp 1-line points that connect cause and trader reaction smoothly. Zero markdown bold (**), zero hashes (#), zero em dashes.',
)

HASHTAG_POOLS = (
    ('#Crypto', '#BinanceSquare'),
    ('#CryptoTrading', '#Altcoins'),
    ('#MarketUpdate', '#BinanceSquare'),
    ('#Crypto', '#Web3'),
    ('#Trading', '#BinanceSquare'),
)

STYLES = {
    'market_detective': ('Break down this live chart like a sharp human trader sharing one clear observation. Use plain trader terms (fakeout, retest, sweep, breakout, dip-buy, chop) where accurate. Explain why the move matters for buyers and sellers. Never use textbook filler like "recorded range", "this flow suggests", or "useful cross-check".',
        ('Key Levels', 'Vol Watch', 'Flip Trigger'),
        ('Fakeout or Breakout?', 'Sup Hold or Sweep?', 'Vol Jump: Who Leads?', 'Bulls Push: Watch This Level'),
        ('Holding this dip or waiting for a lower sweep?', 'Real breakout or fakeout here?', ''), 'MarketAnalysis'),
    'psychology': ('Call out one real trader habit using this live chart: FOMO chasing green candles, panic-selling red wicks, or moving stops. Show why traders fall for it in the moment. Keep it human, blunt, and relatable with zero lecture tone.',
        ('Trader Trap', 'Why It Hurts', 'Clean Rule'),
        ('Chasing Green Wicks?', 'Chart Moved, Plan Gone?', 'FOMO Hits at Res', 'Red Wicks Shake Weak Hands'),
        ('Be honest: chasing this candle or waiting?', 'Still sticking to your levels today?', ''), 'TradingPsychology'),
    'multi_coin': ('Compare the main coin against both verified peers like a quick human watchlist check. Point out which chart looks stronger on the live tape and why that relative strength matters without robotic meta-phrases.',
        ('Lead Chart', 'Peer Tape', 'Risk Check'),
        ('Strongest Chart Now?', 'Same Tape, Diff Strength', 'Leader vs Laggard Check', 'One Runs, Two Lag'),
        ('Rotating into the leader or staying patient?', 'Which chart looks cleanest to you right now?', ''), 'CryptoWatchlist'),
    'myth_qa': ('Bust one common crypto trading myth in plain English (low RSI means instant bounce, high vol means instant moon, tight stop means safe trade) tied directly to this chart, explaining why the myth fails in live markets.',
        ('CT Myth', 'Live Tape', 'Smart Read'),
        ('Myth: Low RSI = Bounce', 'Big Green Candle != Safe Entry', 'Vol Spike Misread Trap', 'Not Every Dip Is a Reversal'),
        ('Do you trust RSI bounces or wait for structure?', 'Wait for the close or buy the wick?', ''), 'CryptoLearning'),
    'meme_learn': ('Write a short, funny, relatable Crypto Twitter style take tied to this live coin (e.g. "Me: waiting for clean retest. Also me: buys top of green candle"). Keep the punchline tight with one sharp explanation of why patience pays underneath.',
        ('Meme Hit', 'Real Trap', 'Clean Play'),
        ('Plan vs FOMO Click', 'Buy Sup Plan, Buy Res Reality', 'Calm Watchlist, Fast Finger', 'Red Panic, Green FOMO'),
        ('Patient sniper or instant FOMO clicker?', 'How many times have you bought the exact local top?', ''), 'CryptoMemes'),
    'risk_clinic': ('Frame one crisp risk trade-off on this chart: chasing mid-range vs waiting for support, or wide stop vs getting wicked out. Explain why entry location controls risk. Plain trader talk, zero textbook jargon.',
        ('R:R Check', 'Break Level', 'Entry Rule'),
        ('Good Chart, Bad Entry', 'Mid-Range Wick Trap', 'Where Setup Breaks', 'Exit First, Entry Next'),
        ('Entering here or waiting for better R:R?', 'Tight stop or wider room on volatile moves?', ''), 'RiskManagement'),
    'crypto_exploration': ('Break down one practical crypto market mechanic tied to this chart (spot liquidity, thin-book slippage, spread, sweep vs break) in plain everyday English, explaining why it moves price fast.',
        ('Book Mechanic', 'Wick Driver', 'Live Signal'),
        ('Thin Books, Sharp Wicks', 'Spot Vol vs Follow-Through', 'What Drives Fast Candles?', 'Spread & Liq Check'),
        ('Trading high-vol alts or sticking to majors?', 'Do you check liquidity depth before entering?', ''), 'CryptoEducation'),
    'community_ethics': ('Spark a sharp, fair debate about crypto feed culture: loud targets vs clear stops, hype posts vs real charts, explaining why clear invalidation protects readers.',
        ('Feed Debate', 'Two Sides', 'Real Edge'),
        ('Loud Targets vs Clear Stops', 'Where Is the Stop Level?', 'Hype Caption vs Chart', 'What Makes a Post Useful?'),
        ('Prefer bold targets or clear invalidation levels?', 'What makes you actually trust a chart post?', ''), 'CryptoCommunity'),
    'signal_review': ('Lay out the conditional setup cleanly with entry, stop, and targets in scannable trader language, explaining why the invalidation level defines the thesis.',
        ('Setup Levels', 'Stop Trigger', 'Risk Note'),
        ('Key Levels: Watch Retest', 'Setup Radar: Levels Now'),
        ('Watching this retest or sitting out?', ''), 'RiskManagement'),
}


def remember_title(title):
    cleaned = str(title or '').strip()
    if not cleaned:
        return
    key = title_key(cleaned)
    if key and all(title_key(t) != key for t in _RECENT_TITLES):
        _RECENT_TITLES.appendleft(cleaned[:140])


def recent_title_history(db_titles, limit=10):
    merged = []
    seen = set()
    for t in list(_RECENT_TITLES) + list(db_titles or ()):
        s = str(t or '').strip()
        if not s:
            continue
        k = title_key(s)
        if k and k not in seen:
            seen.add(k)
            merged.append(s[:140])
            if len(merged) >= limit:
                break
    return merged


def qualitative(metrics, changes):
    change = changes.get('1h')
    volume = metrics.get('relative_volume')
    return {'hourly_direction': 'unavailable' if change is None else 'up' if change > 0 else 'down' if change < 0 else 'flat',
            'volume': 'unavailable' if volume is None else 'above avg' if volume > 1 else 'quiet'}


def peers(settings, db, event):
    now, primary = utc(), event['metrics']
    universe = set(db.state('market_universe', {}).get('symbols', settings.symbols))
    if settings.market_universe != 'top_liquid':
        universe = set(settings.symbols)
    candidates = []
    for row in db.state('latest_market', []):
        symbol, m = row.get('symbol'), row.get('metrics', {})
        if (symbol == event['symbol'] or symbol not in universe or not isinstance(symbol, str)
                or not re.fullmatch(r'[A-Z0-9]{2,12}', symbol)
                or m.get('source') != primary.get('source') or m.get('quote') != primary.get('quote')
                or not 0 <= now - m.get('as_of', 0) <= min(settings.candle_max_age, settings.draft_max_age)
                or abs(m.get('as_of', 0) - event['as_of']) > 900):
            continue
        candidates.append({'symbol': symbol, 'source': m['source'], 'quote': m['quote'], 'as_of': m['as_of'],
                           'metrics': {k: v for k, v in m.items() if k in ('price', 'relative_volume', 'rsi')},
                           'changes': {k: v for k, v in row.get('changes', {}).items() if k in ('1h', '24h')},
                           'observations': qualitative(m, row.get('changes', {}))})
    candidates.sort(key=lambda r: (r['symbol'] not in ('BTC', 'ETH'), -abs(r['changes'].get('24h') or 0), r['symbol']))
    chosen = candidates[:1]
    others = [r for r in candidates if not chosen or r['symbol'] != chosen[0]['symbol']]
    others.sort(key=lambda r: (-(r['changes'].get('24h') or 0), r['symbol']))
    return chosen + others[:1] if len(candidates) >= 2 else []


def plan(settings, db, event):
    progress = db.state('content_mix_progress', {})
    ordinal = int(progress.get('market_drafts', 0))
    slot = int(progress.get('mix_slots', 0))
    signal = event.get('manual_signal_review') or event['category'] in ('setup', 'shock')
    style = 'signal_review' if event['category'] == 'setup' else 'market_detective' if signal else CYCLE[slot % len(CYCLE)]
    related = peers(settings, db, event) if style == 'multi_coin' else []
    if style == 'multi_coin' and len(related) != 2:
        style = 'psychology'
    description, outline, hooks, questions, tag = STYLES[style]
    visible = False
    recent = db.list('draft', since=utc() - 7 * 86400, limit=500)
    db_titles = [r['payload'].get('title', '') for r in recent]
    prior_titles = recent_title_history(db_titles, limit=10)
    all_title_keys = list(dict.fromkeys(title_key(t) for t in list(_RECENT_TITLES) + db_titles if title_key(t)))
    layout_instruction = LAYOUTS[ordinal % len(LAYOUTS)]
    brief = {'version': REVISION, 'style': style, 'ordinal': ordinal, 'slot': slot,
             'instruction': description + ' ' + layout_instruction,
             'layout': ordinal % len(LAYOUTS),
             'article_outline': outline,
             'question': questions[ordinal % len(questions)], 'tag': tag,
             'public_proof': visible, 'related': related,
             'recent_titles': prior_titles[:10],
             '_prior_title_keys': all_title_keys,
             'recent_openings': [r['payload'].get('body', '')[:150] for r in recent[:4]],
             'counts_as_mix_slot': not signal}
    if settings.editorial_rotation:
        from .editorial_rotation import apply
        apply(settings, db, event, brief, recent)
        hooks = (brief.pop('_concept_title'),) if '_concept_title' in brief else hooks
    brief['title'] = choose_title(event['symbol'], hooks, ordinal, list(_RECENT_TITLES) + db_titles)
    brief['suffix'] = suffix(brief, event['symbol'])
    return brief


def title_key(title):
    title = re.sub(r'\$[A-Za-z0-9]+', '', str(title or ''))
    return ' '.join(re.findall(r'[a-z]+', title.lower()))


def choose_title(symbol, hooks, ordinal, history):
    used = {title_key(t) for t in history}
    for offset in range(len(hooks)):
        hook = hooks[(ordinal + offset) % len(hooks)]
        if (ordinal + offset) % 3 == 1:
            candidate = f"{hook} (${symbol})"
        else:
            candidate = f"${symbol}: {hook}"
        if title_key(candidate) not in used and len(candidate) <= 150:
            return candidate
    return f"${symbol}: {hooks[ordinal % len(hooks)]}"


def suffix(brief, symbol):
    related = brief['related']
    context = ''
    if related:
        a, b = related
        context = (f"Peer tape: ${a['symbol']} hourly {a['observations']['hourly_direction']} ({a['observations']['volume']} vol), "
                   f"${b['symbol']} hourly {b['observations']['hourly_direction']} ({b['observations']['volume']} vol).")
    assets = [symbol] + [r['symbol'] for r in related]
    pool = HASHTAG_POOLS[brief['ordinal'] % len(HASHTAG_POOLS)]
    tags = ['#' + s for s in assets] + list(pool)
    tags = list(dict.fromkeys(tags))[:3 if len(assets) == 1 else 4]
    parts = [p for p in (context, brief['question'], ' '.join(tags)) if p]
    return '\n\n'.join(parts)


def strip_metadata(text, evidence):
    footer = evidence.get('transport_footer', '')
    if footer and text.endswith('\n\n' + footer):
        text = text[:-(len(footer) + 2)]
    text = re.sub(r'(?m)^Binance spot proof for \$[A-Z0-9]+:[^\n]*(?:\nSource:[^\n]*)?', '', text)
    if not evidence.get('signal_setup'):
        text = re.sub(r'(?ms)^Recorded evidence for \$[A-Z0-9]+:.*\Z', '', text)
    timestamp = re.escape(evidence['timestamp'])
    source = re.escape(evidence['source'])
    text = re.sub(r'(?:Source:\s*' + source + r'(?:\s+spot candles)?\.?\s*)?'
                  r'(?:Data timestamp|Closed-candle timestamp):\s*' + timestamp + r'\.?', '', text, flags=re.I)
    text = re.sub(r'\bSource\s*:?[ \t]*' + source + r'(?:\s+spot candles)?\s*(?:at\s+)?' + timestamp + r'\.?', '', text, flags=re.I)
    text = re.sub(r'\bSource\s*:\s*' + source + r'(?:\s+spot candles)?\.?', '', text, flags=re.I)
    text = text.replace(evidence['timestamp'], '').replace('[audit:' + evidence['source'] + '|]', '')
    return re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', text).strip()


def format_result(raw, evidence):
    brief = evidence.get('editorial_brief')
    if not brief:
        return dict(raw)
    body = strip_metadata(raw['body'], evidence)
    body = re.sub(r'(?<!\w)#[A-Za-z][A-Za-z0-9_]*', '', body)
    # Enforce clean plain text: zero markdown bold/italics/hashes, zero em/en dashes.
    body = re.sub(r'(?m)^\s{0,3}#{1,6}\s+', '', body)
    body = re.sub(r'\*\*([^\n*]+)\*\*', r'\1', body)
    body = re.sub(r'__([^\n_]+)__', r'\1', body)
    body = body.replace('**', '').replace('__', '')
    body = body.replace('\u2014', '. ').replace('\u2013', '-')
    emojis = list(re.finditer(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', body))
    for match in reversed(emojis[1:]):
        body = body[:match.start()] + body[match.end():]
    question = brief['question']
    if question:
        body = body.replace(question, '').rstrip()
    body = body.replace(DISCLAIMER, '').replace('Probabilistic market research, not a recommendation or guaranteed return.', '').rstrip()
    from .editorial_hooks import readable_opening
    body = readable_opening(body, evidence['symbol'])
    public_suffix = suffix({**brief, 'question': ''}, evidence['symbol']) if '?' in body else brief['suffix']
    body = body + '\n\n' + public_suffix + '\n\n' + DISCLAIMER
    body = body.replace('\u2014', '. ').replace('\u2013', '-').replace('**', '').replace('__', '')
    title = brief['title'].replace('\u2014', ': ').replace('\u2013', '-').replace('**', '').replace('__', '')
    proposed = re.sub(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', '', raw['title']).strip().replace('\u2014', ': ').replace('\u2013', '-').replace('**', '').replace('__', '')
    boring = re.search(r'volume[- ]driven|volume (?:context|analysis|outlook)|market observations|heuristic|\banalysis$', proposed, re.I)
    if (10 <= len(proposed) <= 110 and not boring
            and title_key(proposed) not in brief.get('_prior_title_keys', ())):
        sym = evidence['symbol']
        cleaned = re.sub(r'^\$?' + re.escape(sym) + r'\s*[:\-]\s*', '', proposed, flags=re.I).strip()
        if brief['ordinal'] % 3 == 1 and '$' + sym not in cleaned:
            title = f"{cleaned} (${sym})"
        else:
            title = '$' + sym + ': ' + cleaned if '$' + sym not in cleaned else cleaned
    remember_title(title)
    return {**raw, 'title': title, 'body': body, 'content_rendered_version': REVISION,
            'presentation_suffix': public_suffix}


def provenance(event, brief):
    evidence = {'source': event['metrics']['source'], 'timestamp': stamp(event['as_of']),
                'event_digest': digest(event), 'related': brief['related']}
    evidence['digest'] = digest(evidence)
    return evidence


def valid_provenance(draft):
    stored, event = draft.get('internal_evidence'), draft.get('event')
    if draft.get('content_mix_version') != REVISION or not isinstance(stored, dict) or not event:
        return False
    expected = {'source': event['metrics']['source'], 'timestamp': stamp(event['as_of']),
                'event_digest': digest(event), 'related': stored.get('related', [])}
    return {**expected, 'digest': digest(expected)} == stored


def commit_progress(db, brief):
    progress = db.state('content_mix_progress', {})
    progress['total_drafts'] = int(progress.get('total_drafts', progress.get('market_drafts', 0))) + 1
    progress['market_drafts'] = int(progress.get('market_drafts', 0)) + 1
    progress['mix_slots'] = int(progress.get('mix_slots', 0)) + int(brief['counts_as_mix_slot'])
    progress['proof_shown'] = int(progress.get('proof_shown', 0)) + int(brief['public_proof'])
    progress['last_style'] = brief['style']
    if brief.get('concept'):
        from .editorial_rotation import remember
        remember(progress, brief['concept'])
    db.set('content_mix_progress', progress)


def commit_education(db):
    progress = db.state('content_mix_progress', {})
    progress['total_drafts'] = int(progress.get('total_drafts', progress.get('market_drafts', 0))) + 1
    db.set('content_mix_progress', progress)
