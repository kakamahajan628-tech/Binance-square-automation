"""Content presentation only. No scheduling, network, publishing or image work."""
import re
from .models import digest, stamp, utc

REVISION = '2026-10-06-content-mix-1'
DISCLAIMER = 'Not financial advice · DYOR.'
CYCLE = ('market_detective', 'meme_learn', 'multi_coin', 'myth_qa', 'psychology',
         'market_detective', 'meme_learn', 'risk_clinic', 'multi_coin', 'market_detective',
         'meme_learn', 'myth_qa', 'multi_coin', 'psychology', 'market_detective',
         'meme_learn', 'risk_clinic', 'crypto_exploration', 'multi_coin', 'market_detective')
STYLES = {
    'market_detective': ('Write like a sharp Binance Square trader breaking down a live chart. Use concise, abbreviated plain-text headings (Tape Tension, Key Levels, Flip Trigger) on separate lines with zero markdown bold (**), zero hashes (#), and zero em dashes. Keep each section to 1-2 tight lines using natural trader terms (fakeout, retest, sweep, breakout, dip-buy, FOMO, chop) where accurate.',
        ('Tape Tension', 'Key Levels', 'Flip Trigger'),
        ('Fakeout or Breakout?', 'Sup Hold or Sweep?', 'Vol Jump: Who Leads?', 'Bulls Push: Watch This Level'),
        ('Breakout (A) or Fakeout (B)? Drop A or B below.', 'Buying dip (A) or waiting retest (B)? Drop A or B.'), 'MarketAnalysis'),
    'psychology': ('Call out one real trader habit using this live chart: FOMO chasing green candles, panic-selling red wicks, moving stops, or revenge entries. Use concise plain-text headings (Trader Trap, Why It Hurts, Clean Rule) with zero markdown bold, zero hashes, and zero em dashes. Keep it punchy and direct.',
        ('Trader Trap', 'Why It Hurts', 'Clean Rule'),
        ('Chasing Green Wicks?', 'Chart Moved, Plan Gone?', 'FOMO Hits at Res', 'Red Wicks Shake Weak Hands'),
        ('Chasing move (A) or waiting pullback (B)? Drop A or B.', 'Sniping levels (A) or FOMO clicking (B)? Comment A or B.'), 'TradingPsychology'),
    'multi_coin': ('Compare the main coin against both verified peers like a quick watchlist check. Use concise plain-text headings (Lead Chart, Peer Tape, Edge Check) with zero markdown bold, zero hashes, and zero em dashes. Highlight which chart looks stronger on the hourly/daily tape without claiming unproven correlation.',
        ('Lead Chart', 'Peer Tape', 'Edge Check'),
        ('Strongest Chart Now?', 'Same Tape, Diff Strength', 'Leader vs Laggard Check', 'One Runs, Two Lag'),
        ('Trading leader (A) or laggard bounce (B)? Drop A or B.', 'Rotating into strength (A) or staying cash (B)? Drop A or B.'), 'CryptoWatchlist'),
    'myth_qa': ('Bust one popular CT trading myth in plain trader English (low RSI means instant bounce, high vol means instant moon, tight stop means safe trade). Use concise plain-text headings (CT Myth, Live Tape, Smart Read) with zero markdown bold, zero hashes, and zero em dashes.',
        ('CT Myth', 'Live Tape', 'Smart Read'),
        ('Myth: Low RSI = Bounce', 'Big Green Candle != Safe Entry', 'Vol Spike Misread Trap', 'Not Every Dip Is a Reversal'),
        ('Trust RSI bounce (A) or wait structure (B)? Drop A or B.', 'Wait close (A) or buy wick (B)? Comment A or B.'), 'CryptoLearning'),
    'meme_learn': ('Write a short, punchy Crypto Twitter style meme-post tied to this live coin (e.g. "Me: waiting for clean retest. Also me: buys top of green candle"). Use concise plain-text headings (Meme Hit, Real Trap, Clean Play) with zero markdown bold, zero hashes, and zero em dashes. Keep it tight and sharp.',
        ('Meme Hit', 'Real Trap', 'Clean Play'),
        ('Plan vs FOMO Click', 'Buy Sup Plan, Buy Res Reality', 'Calm Watchlist, Fast Finger', 'Red Panic, Green FOMO'),
        ('Patient sniper (A) or FOMO clicker (B)? Drop A or B.', 'Wait retest (A) or market buy (B)? Comment A or B.'), 'CryptoMemes'),
    'risk_clinic': ('Frame one crisp risk trade-off on this chart: chasing mid-range vs waiting for support, wide stop vs wick-out, or partial TP vs holding. Use concise plain-text headings (R:R Check, Break Level, Entry Rule) with zero markdown bold, zero hashes, and zero em dashes.',
        ('R:R Check', 'Break Level', 'Entry Rule'),
        ('Good Chart, Bad Entry', 'Mid-Range Wick Trap', 'Where Setup Breaks', 'Exit First, Entry Next'),
        ('Enter here (A) or wait better R:R (B)? Drop A or B.', 'Tight stop (A) or wider room (B)? Comment A or B.'), 'RiskManagement'),
    'crypto_exploration': ('Break down one practical crypto market mechanic tied to this chart (spot liquidity, thin-book slippage, spread, sweep vs break) in crisp plain English. Use concise plain-text headings (Book Mechanic, Wick Driver, Live Signal) with zero markdown bold, zero hashes, and zero em dashes.',
        ('Book Mechanic', 'Wick Driver', 'Live Signal'),
        ('Thin Books, Sharp Wicks', 'Spot Vol vs Follow-Through', 'What Drives Fast Candles?', 'Spread & Liq Check'),
        ('Trade high-vol alts (A) or stick to majors (B)? Drop A or B.', 'Check order book first (A) or chart only (B)? Drop A or B.'), 'CryptoEducation'),
    'community_ethics': ('Spark a sharp, fair debate about crypto feed culture: loud targets vs clear stops, hype posts vs real charts. Use concise plain-text headings (Feed Debate, Two Sides, Real Edge) with zero markdown bold, zero hashes, and zero em dashes.',
        ('Feed Debate', 'Two Sides', 'Real Edge'),
        ('Loud Targets vs Clear Stops', 'Where Is the Stop Level?', 'Hype Caption vs Chart', 'What Makes a Post Useful?'),
        ('Prefer bold targets (A) or clear stops (B)? Drop A or B.', 'Trust chart levels (A) or hype calls (B)? Comment A or B.'), 'CryptoCommunity'),
    'signal_review': ('Lay out the conditional setup cleanly with entry, stop, and targets in scannable trader language. Use concise plain-text headings (Setup Levels, Stop Trigger, Risk Note) with zero markdown bold, zero hashes, and zero em dashes.',
        ('Setup Levels', 'Stop Trigger', 'Risk Note'),
        ('Key Levels: Watch Retest', 'Setup Radar: Levels Now'),
        ('Watching retest (A) or sitting out (B)? Drop A or B.',), 'RiskManagement'),
}

def qualitative(metrics, changes):
    change = changes.get('1h')
    volume = metrics.get('relative_volume')
    return {'hourly_direction': 'unavailable' if change is None else 'up' if change > 0 else 'down' if change < 0 else 'flat',
            'volume': 'unavailable' if volume is None else 'above its baseline' if volume > 1 else 'not above its baseline'}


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
    # Benchmark if available, then a current watchlist mover. No claimed sectors,
    # global trending rank or measured correlation are synthesized.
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
        style = 'psychology'  # No stale comparisons or ticker stuffing to fill a ratio.
    description, outline, hooks, questions, tag = STYLES[style]
    total = int(progress.get('total_drafts', ordinal))
    # Public proof footer retired by request; historical counters remain intact.
    visible = False
    recent = db.list('draft', since=utc() - 7 * 86400, limit=500)
    prior_titles = [r['payload'].get('title', '') for r in recent]
    brief = {'version': REVISION, 'style': style, 'ordinal': ordinal, 'slot': slot,
             'instruction': description, 'article_outline': outline,
             'question': questions[ordinal % len(questions)], 'tag': tag,
             'public_proof': visible, 'related': related,
             'recent_titles': prior_titles[:6],
             '_prior_title_keys': [title_key(t) for t in prior_titles],
             'recent_openings': [r['payload'].get('body', '')[:150] for r in recent[:4]],
             'counts_as_mix_slot': not signal}
    if settings.editorial_rotation:
        from .editorial_rotation import apply
        apply(settings, db, event, brief, recent)
        hooks = (brief.pop('_concept_title'),) if '_concept_title' in brief else hooks
    brief['title'] = choose_title(event['symbol'], hooks, ordinal, prior_titles)
    brief['suffix'] = suffix(brief, event['symbol'])
    return brief


def title_key(title):
    title = re.sub(r'\$[A-Za-z0-9]+', '', title)
    return ' '.join(re.findall(r'[a-z]+', title.lower()))


def choose_title(symbol, hooks, ordinal, history):
    used = {title_key(t) for t in history}
    # Exhaust real angles; decorative prefixes must not fake a new idea.
    for offset in range(len(hooks)):
        hook = hooks[(ordinal + offset) % len(hooks)]
        candidate = '$' + symbol + ': ' + hook
        if title_key(candidate) not in used and len(candidate) <= 150:
            return candidate
    # An AI-authored unique hook is preferred at formatting time; this bounded
    # fallback does not exempt any draft from semantic duplicate validation.
    return '$' + symbol + ': ' + hooks[ordinal % len(hooks)]


def suffix(brief, symbol):
    related = brief['related']
    context = ''
    if related:
        a, b = related
        intro = ('Watchlist contrast', 'A useful cross-check', 'For a wider view', 'The comparison to keep in mind')[brief['ordinal'] % 4]
        context = (f"{intro}: ${a['symbol']} has hourly direction {a['observations']['hourly_direction']} and volume "
                   f"{a['observations']['volume']}; ${b['symbol']} has hourly direction {b['observations']['hourly_direction']} "
                   f"and volume {b['observations']['volume']}. This alone does not establish correlation.")
    assets = [symbol] + [r['symbol'] for r in related]
    tags = ['#' + s for s in assets] + ['#' + brief['tag'], '#BinanceSquare', '#CryptoLearning']
    tags = list(dict.fromkeys(tags))[:4 if len(assets) == 1 else 5]
    return '\n\n'.join(p for p in (context, brief['question'], ' '.join(tags)) if p)


def strip_metadata(text, evidence):
    # The intermediate provider/router result retains source+time for its
    # unchanged validation contract. Only the public rendering drops metadata.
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
    # Source/time occur only as presentation metadata, not substantive prose.
    text = text.replace(evidence['timestamp'], '').replace('[audit:' + evidence['source'] + '|]', '')
    return re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', text).strip()


def format_result(raw, evidence):
    brief = evidence.get('editorial_brief')
    if not brief:
        return dict(raw)
    body = strip_metadata(raw['body'], evidence)
    body = re.sub(r'(?<!\w)#[A-Za-z][A-Za-z0-9_]*', '', body)  # Relevant tags are application-owned.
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
    body = body.replace(question, '').rstrip()
    body = body.replace(DISCLAIMER, '').replace('Probabilistic market research, not a recommendation or guaranteed return.', '').rstrip()
    from .editorial_hooks import readable_opening
    body = readable_opening(body, evidence['symbol'])
    # A question-led post already invites reflection; do not append another
    # mechanically repeated question after its explanation.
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
        title = '$' + sym + ': ' + cleaned if '$' + sym not in cleaned else cleaned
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
