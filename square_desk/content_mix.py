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
    'market_detective': ('Write like a sharp Crypto Twitter / Binance Square trader breaking down a live chart. Use natural trader terms (fakeout, retest, sweep, breakout, dip-buying, FOMO, chop) where accurate, never textbook jargon. Open with a punchy tension line, give 2-3 crisp level/volume takeaways, and state what breaks the thesis.',
        ('The live chart tension', 'Key levels and volume clue', 'What flips the bias'),
        ('Fakeout or Real Breakout?', 'Support Holding by a Thread?', 'Big Volume Jump: Who Takes Control Next?', 'Bulls Pushing, But Watch This Level'),
        ('Real breakout or classic fakeout — which side are you on?', 'Buying this dip or waiting for a clean retest?'), 'MarketAnalysis'),
    'psychology': ('Call out one real trader habit using this live chart as context: FOMO chasing green candles, panic-selling red wicks, moving stops, or revenge trading. Keep it punchy, relatable and human — zero lecture tone.',
        ('The trader trap right now', 'Why it wrecks entries', 'One rule to stay sharp'),
        ('Chasing Green Candles Again?', 'The Chart Moved. Did Your Plan Just Disappear?', 'FOMO Hits Hardest Right at Resistance', 'Panic Wicks Shake Out Weak Hands Fast'),
        ('Be honest: chasing this move or waiting for a pullback?', 'What keeps you from FOMO-clicking on a fast candle?'), 'TradingPsychology'),
    'multi_coin': ('Compare the main coin against both verified peers like a quick Binance Square watchlist check. Highlight which chart looks stronger on the hourly/daily tape without claiming unproven correlation or sector hype.',
        ('Main coin pulse', 'Peer tape comparison', 'Where the edge sits'),
        ('Strongest Chart on the Watchlist Right Now?', 'Same Tape, Very Different Strength', 'Leader vs Laggard: Which One Holds?', 'One Chart Is Running, Two Are Lagging'),
        ('Rotating into the leader or hunting the laggard bounce?', 'Which of these charts would you actually trade today?'), 'CryptoWatchlist'),
    'myth_qa': ('Bust one popular CT trading myth in plain trader English (oversold RSI means instant bounce, big volume means instant moon, tight stop means safe trade). Connect it directly to the live observation.',
        ('The CT myth', 'What the chart actually shows', 'How smart traders read it'),
        ('Myth: Low RSI Means an Instant Bounce', 'Loud Green Candle Does Not Equal Safe Entry', 'Why Most Traders Misread Volume Spikes', 'Stop Calling Every Dip a Reversal'),
        ('Which crypto myth burned you the hardest?', 'Do you trust RSI bounces or wait for structure first?'), 'CryptoLearning'),
    'meme_learn': ('Write a short, genuinely funny, relatable Crypto Twitter style meme-post tied to this live coin (e.g. "Me: I will wait for a clean retest. Also me: buys the exact top of a 15m green candle"). Keep the punchline tight and drop one sharp trader takeaway right underneath. No shaming or fake profit claims.',
        ('The relatable meme moment', 'Why every trader falls for it', 'The smarter play'),
        ('Me Waiting for a Retest vs Me Seeing One Green Candle', 'Plan: Buy Support. Reality: Buys Exact Resistance', 'The Watchlist Is Calm. My Trigger Finger Is Not', 'Paper Hands on Red, FOMO Hands on Green'),
        ('Tag your trading habit: patient sniper or instant FOMO clicker?', 'Be real — how many times have you bought the exact local top?'), 'CryptoMemes'),
    'risk_clinic': ('Frame one crisp risk trade-off on this chart: chasing mid-range vs waiting for support, wide stop vs getting wicked out, or taking partial profit vs holding for more. Use plain trader talk, no invented PnL.',
        ('The entry vs risk trade-off', 'Where the setup invalidates', 'Quick pre-entry check'),
        ('Good Chart, Bad Entry Still Loses Money', 'Chasing Mid-Range Is How Wicks Catch You', 'Where Does This Move Actually Break?', 'Define the Exit Before the Entry'),
        ('Would you enter here or wait for a better R:R level?', 'Tight stop or room to breathe on volatile moves?'), 'RiskManagement'),
    'crypto_exploration': ('Break down one practical crypto market mechanic tied to this chart (spot liquidity, slippage on thin books, spread, breakout vs sweep) in crisp plain English with a simple analogy.',
        ('The mechanic in action', 'Why it moves the candle', 'How to spot it live'),
        ('Why Thin Liquidity Turns Small Moves Into Wicks', 'Spot Volume vs Real Follow-Through', 'What Actually Moves a Fast Candle?', 'Reading Spread and Liquidity on Volatile Coins'),
        ('Have you ever been wicked out by thin liquidity?', 'What do you check first before trading a high-volatility alt?'), 'CryptoEducation'),
    'community_ethics': ('Spark a sharp, fair debate about crypto feed culture: loud price targets vs clear invalidation, hype threads vs actual charts, or why traders ignore risk until a dump hits.',
        ('The CT debate', 'Both sides of the take', 'What actually helps traders'),
        ('Loud Targets Get Clicks, Clear Stops Save Accounts', 'Why Nobody Posts Their Invalidation Level', 'Hype Caption vs Actual Chart Reality', 'What Makes a Crypto Post Actually Useful?'),
        ('Do you prefer bold calls or clear invalidation levels?', 'What makes you actually click and trust a crypto post?'), 'CryptoCommunity'),
    'signal_review': ('Lay out the conditional setup cleanly with entry, invalidation, and targets in scannable trader language. Keep all heuristic and risk limits clear without sounding robotic.',
        ('Conditional levels', 'Invalidation trigger', 'Execution caveats'),
        ('Key Levels on Radar: Watch the Retest', 'Conditional Setup: Levels That Matter Now'),
        ('Watching this retest or sitting on hands?',), 'RiskManagement'),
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
    # Keep the existing no-em-dash writing rule. Limit emoji to one rather than
    # decorating every heading or using visual urgency.
    body = body.replace('\u2014', '. ')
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
    title = brief['title']
    proposed = re.sub(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]', '', raw['title']).strip().replace('\u2014', ': ')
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
