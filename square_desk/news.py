"""Low-egress Binance official announcements & high-impact breaking crypto news engine."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import html
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
import httpx

from .models import digest, utc
from .db_actor import run_db

BINANCE_CMS_URL = (
    'https://www.binance.com/bapi/composite/v1/public/cms/article/list/query'
    '?type=1&pageNo=1&pageSize=10'
)
BINANCE_ARTICLE_BASE = 'https://www.binance.com/en/support/announcement/'

DEFAULT_BREAKING_FEEDS = (
    ('CoinDesk', 'https://www.coindesk.com/arc/outboundfeeds/rss/'),
    ('Cointelegraph', 'https://cointelegraph.com/rss'),
    ('Decrypt', 'https://decrypt.co/feed'),
)

# High-impact Binance announcement catalog IDs:
# 48 = New Cryptocurrency Listing, 49 = Latest Binance News, 161 = Delisting
BINANCE_PRIORITY_CATALOGS = {48, 49, 161}

NOISE_PATTERN = re.compile(
    r'\b('
    r'price prediction|sponsored|press release|how to buy|best crypto|top \d+|'
    r'presale|podcast|opinion:|weekly recap|quiz|learn & earn|learn and earn|'
    r'dual investment|simple earn|auto-invest|copy trading|vip loan|loanable|'
    r'margin pairs?|binance convert|locked products?|flexible products?|'
    r'collateral ratio|tick size|leverage & margin tiers?|trading bots?|'
    r'fiat channel|p2p merchant|referral|word of the day|wodl|giveaway|'
    r'complete missions|share \d|win a share|trading competition|fee discount|'
    r'maintenance update|wallet maintenance'
    r')\b',
    re.I,
)

TIER1_BINANCE_PATTERN = re.compile(
    r'\b('
    r'will list|launchpool|hodler airdrops?|megadrop|delist|will remove|'
    r'perpetual contract|usd.?-m|coin-m|pre-market|alpha|spot trading|'
    r'token swap|rebrand|network upgrade|hard fork'
    r')\b',
    re.I,
)

MAJOR_MACRO_PATTERN = re.compile(
    r'\b('
    r'sec\b|etf\b|fed\b|fomc|cpi\b|powell|blackrock|fidelity|microstrategy|'
    r'strategy buys|treasury|trump|binance|coinbase|tether|circle|usdt|usdc|'
    r'vitalik|cz\b|saylor|grayscale|vaneck|jpmorgan|goldman|interest rate|'
    r'tariff|regulation|lawsuit|settlement|approved|approval'
    r')\b',
    re.I,
)

MAJOR_EVENT_PATTERN = re.compile(
    r'\b('
    r'hack|hacked|exploit|drained|stolen|breach|all-time high|ath\b|'
    r'liquidation|liquidated|billion|surges?|plunges?|crashes?|soars?|'
    r'breaks? \$|whale|airdrop|mainnet|upgrade|hard fork|burn|buyback|'
    r'outflow|inflow|record high|bankruptcy|insolvency|halted|suspend'
    r')\b',
    re.I,
)

COIN_NAME_MAP = (
    (re.compile(r'\b(bitcoin|btc)\b', re.I), 'BTC'),
    (re.compile(r'\b(ethereum|ether|eth)\b', re.I), 'ETH'),
    (re.compile(r'\b(solana|sol)\b', re.I), 'SOL'),
    (re.compile(r'\b(bnb|binance coin)\b', re.I), 'BNB'),
    (re.compile(r'\b(ripple|xrp)\b', re.I), 'XRP'),
    (re.compile(r'\b(dogecoin|doge)\b', re.I), 'DOGE'),
    (re.compile(r'\b(cardano|ada)\b', re.I), 'ADA'),
    (re.compile(r'\b(avalanche|avax)\b', re.I), 'AVAX'),
    (re.compile(r'\b(chainlink|link)\b', re.I), 'LINK'),
    (re.compile(r'\b(sui)\b', re.I), 'SUI'),
    (re.compile(r'\b(pepe)\b', re.I), 'PEPE'),
    (re.compile(r'\b(toncoin|ton)\b', re.I), 'TON'),
    (re.compile(r'\b(arbitrum|arb)\b', re.I), 'ARB'),
    (re.compile(r'\b(optimism|op)\b', re.I), 'OP'),
    (re.compile(r'\b(near protocol|near)\b', re.I), 'NEAR'),
    (re.compile(r'\b(polkadot|dot)\b', re.I), 'DOT'),
    (re.compile(r'\b(litecoin|ltc)\b', re.I), 'LTC'),
    (re.compile(r'\b(uniswap|uni)\b', re.I), 'UNI'),
    (re.compile(r'\b(aave)\b', re.I), 'AAVE'),
)


def _clean_text(text):
    text = html.unescape(str(text or ''))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = text.replace('\u2014', ' - ').replace('\u2013', '-').replace('\u2018', "'").replace('\u2019', "'")
    text = text.replace('\u201c', '"').replace('\u201d', '"')
    text = re.sub(r'[\x00-\x1f\x7f]+', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


_NON_TICKER_CAPS = {
    'USD', 'USDT', 'USDC', 'FDUSD', 'TRY', 'EUR', 'UTC', 'APR', 'APY', 'VIP',
    'SEC', 'ETF', 'FED', 'CPI', 'FOMC', 'ATH', 'CEO', 'AI', 'NFT', 'DAO',
    'DEX', 'CEX', 'PNL', 'ROI', 'TVL', 'KYC', 'AML', 'API', 'RSS', 'BINANCE',
    'WILL', 'LIST', 'DELIST', 'WITH', 'SEED', 'TAG', 'APPLIED', 'ON', 'OF',
    'TO', 'IN', 'AT', 'BY', 'FOR', 'AND', 'THE', 'NEW', 'SPOT', 'MARGIN',
    'FUTURES', 'PERP', 'NOTICE', 'ALERT', 'BREAKING', 'UPDATE', 'REMOVE',
    'REMOVAL', 'TRADING', 'PAIR', 'PAIRS', 'SUPPORT', 'TOKEN', 'COIN',
    'NETWORK', 'UPGRADE', 'SWAP', 'REBRAND', 'LAUNCHPOOL', 'HODLER',
    'AIRDROP', 'MEGADROP', 'ALPHA', 'PRE', 'MARKET', 'NOW', 'TOP', 'LIVE',
}


def extract_ticker(title, summary=''):
    # 1. Explicit parenthetical ticker in Binance listings, e.g. "Binance Will List FooBar (FOO)"
    m = re.search(r'\(([A-Z0-9]{2,10})\)', title)
    if m and m.group(1) not in _NON_TICKER_CAPS:
        return m.group(1)
    # 2. Explicit $TICKER mention
    m2 = re.search(r'\$([A-Z0-9]{2,10})\b', title)
    if m2 and m2.group(1) not in _NON_TICKER_CAPS:
        return m2.group(1)
    # 3. Known major coin names in title
    for pat, sym in COIN_NAME_MAP:
        if pat.search(title):
            return sym
    # 4. Standalone all-caps ticker in title (e.g. "Binance Will Delist PNUT on 2026-12-16")
    for tok in re.findall(r'\b([A-Z]{2,10})\b', title):
        if tok not in _NON_TICKER_CAPS:
            return tok
    # 5. Known major coin names in summary
    for pat, sym in COIN_NAME_MAP:
        if pat.search(summary[:300]):
            return sym
    return 'BTC'


def classify_news(title, is_binance=False, catalog_id=None):
    low = title.lower()
    if is_binance:
        if catalog_id == 161 or 'delist' in low or 'will remove' in low:
            return 'DELISTING ALERT', 'binance_delist'
        if 'launchpool' in low or 'hodler airdrop' in low or 'megadrop' in low:
            return 'BINANCE LAUNCHPOOL', 'binance_launchpool'
        if catalog_id == 48 or 'will list' in low or 'perpetual' in low or 'futures' in low:
            return 'NEW BINANCE LISTING', 'binance_listing'
        return 'BINANCE ANNOUNCEMENT', 'binance_update'
    if re.search(r'\b(hack|hacked|exploit|drained|stolen|breach)\b', low):
        return 'SECURITY ALERT', 'security'
    if re.search(r'\b(sec|etf|fed|fomc|cpi|tariff|regulation|approved|lawsuit)\b', low):
        return 'MACRO / REGULATORY', 'macro'
    return 'BREAKING CRYPTO NEWS', 'breaking'


def score_news_item(title, *, is_binance=False, catalog_id=None, published_at=None, now=None):
    """Score headline quality (0..120). Strict filter: quality over quantity."""
    now = utc() if now is None else now
    clean = _clean_text(title)
    if len(clean) < 18 or NOISE_PATTERN.search(clean):
        return 0
    max_age = 8 * 3600 if is_binance else 6 * 3600
    if published_at is not None:
        age = now - published_at
        if age < -600 or age > max_age:
            return 0

    score = 0
    if is_binance:
        if catalog_id == 48 and re.search(r'\b(will list|perpetual|futures|launchpool|hodler|megadrop)\b', clean, re.I):
            score += 100
        elif catalog_id == 161 or re.search(r'\b(delist|will remove)\b', clean, re.I):
            score += 95
        elif TIER1_BINANCE_PATTERN.search(clean):
            score += 85
        else:
            # Ignore generic low-impact Binance promos/notices
            return 0
    else:
        macro_hits = len(MAJOR_MACRO_PATTERN.findall(clean))
        event_hits = len(MAJOR_EVENT_PATTERN.findall(clean))
        coin_hit = any(pat.search(clean) for pat, _ in COIN_NAME_MAP[:10])
        score += min(55, macro_hits * 32)
        score += min(45, event_hits * 28)
        if coin_hit:
            score += 20
        # Require at least a real catalyst/event, not just a coin mention
        if macro_hits == 0 and event_hits == 0:
            return 0
    return score


def build_breaking_draft(item, news_id):
    """Build a crisp, trader-focused, compliance-safe breaking news post (60-90 words)."""
    title = _clean_text(item['title'])
    source_name = _clean_text(item['source_name'])
    ticker = extract_ticker(title, item.get('summary', ''))
    badge, kind = classify_news(title, is_binance=item.get('is_binance', False), catalog_id=item.get('catalog_id'))

    prefix = 'BINANCE: ' if item.get('is_binance') else 'BREAKING: '
    clean_title = title
    if clean_title.lower().startswith(('breaking:', 'binance:')):
        clean_title = clean_title.split(':', 1)[1].strip()
    draft_title = f'{prefix}{clean_title}'[:165]

    if kind == 'binance_listing':
        hook = f'${ticker} just hit the official Binance listing wire, and fresh liquidity usually triggers sharp two-way volatility in the opening session.'
        bullets = (
            f'- Event: {clean_title}.',
            '- Liquidity watch: New Binance pairs often see an initial spike followed by a fast sweep of early breakout buyers.',
            '- Key discipline: Wait for the first 15m structure to settle before chasing vertical green candles.',
        )
        cta = 'Trading the launch volatility (A) or waiting for the first pullback (B)? Drop A or B below!'
    elif kind == 'binance_delist':
        hook = f'${ticker} faces a major liquidity shock after Binance announced a removal notice, which typically accelerates exit flows and thin-book wicks.'
        bullets = (
            f'- Notice: {clean_title}.',
            '- Risk check: Delisting announcements often trigger dead-cat bounces that trap late dip buyers.',
            '- Positioning: Review open spot or margin exposure early before order books thin out further.',
        )
        cta = 'Cutting risk immediately (A) or expecting a short squeeze bounce first (B)? Comment A or B!'
    elif kind == 'binance_launchpool':
        hook = f'Binance just rolled out a fresh reward event tied to ${ticker} and $BNB, drawing fast capital rotation across spot and staking pools.'
        bullets = (
            f'- Announcement: {clean_title}.',
            '- Flow watch: Launchpool and HODLer events often lift $BNB demand ahead of snapshot windows.',
            '- Post-farm risk: Watch for profit-taking once reward distribution goes live.',
        )
        cta = 'Farming this launch (A) or staying on the sidelines (B)? Drop A or B below!'
    elif kind == 'security':
        hook = f'A major crypto security headline just broke around ${ticker}, and fast-moving incident news tends to spark knee-jerk liquidations.'
        bullets = (
            f'- Headline: {clean_title}.',
            '- Volatility watch: Verify official protocol statements before reacting to early social media rumors.',
            '- Risk rule: Tight liquidity during security alerts can widen spreads sharply across exchanges.',
        )
        cta = 'Buying the fear dip (A) or waiting for full confirmation (B)? Comment A or B!'
    elif kind == 'macro':
        hook = f'A high-impact macro and regulatory headline just hit the wire for ${ticker}, putting key support and resistance levels back in play.'
        bullets = (
            f'- Update: {clean_title}.',
            '- Market impact: Macro headlines frequently sweep both sides of the range before choosing a clean hourly direction.',
            '- Watch next: Track volume follow-through on the next closed candle instead of chasing the first spike.',
        )
        cta = 'Bullish catalyst (A) or classic sell-the-news trap (B)? Drop A or B below!'
    else:
        hook = f'Fresh breaking crypto news just landed for ${ticker}, putting momentum traders on alert for a volatility expansion.'
        bullets = (
            f'- Headline: {clean_title}.',
            '- Trader focus: Watch whether spot volume confirms the initial reaction or fades back into the prior range.',
            '- Discipline: Let price prove acceptance above or below key levels before committing size.',
        )
        cta = 'Real trend catalyst (A) or short-lived noise (B)? Drop A or B below!'

    tags = f'${ticker} #CryptoNews #BinanceSquare #BreakingNews'
    if item.get('is_binance') and ticker != 'BNB':
        tags = f'${ticker} $BNB #Binance #CryptoNews #BinanceSquare'

    b1 = re.sub(r'^-\s*', '', bullets[0]) if len(bullets) > 0 else clean_title
    b2 = re.sub(r'^-\s*', '', bullets[1]) if len(bullets) > 1 else ''
    b3 = re.sub(r'^-\s*', '', bullets[2]) if len(bullets) > 2 else ''
    body = (
        f'{hook}\n\n'
        f'Key Wire\n{b1}\n\n'
        f'Vol Watch\n{b2}\n\n'
        f'Trade Plan\n{b3}\n\n'
        f'Source: {source_name}.\n\n'
        f'{cta}\n\n'
        f'{tags}\n\n'
        'Not financial advice · DYOR.'
    ).replace('\u2014', '. ').replace('\u2013', '-').replace('**', '').replace('__', '')

    return {
        'title': draft_title,
        'body': body,
        'category': 'news',
        'priority': 95 if item.get('score', 0) >= 90 else 90,
        'risk': 'medium',
        'article': False,
        'news_id': news_id,
        'news_verification': 'verified',
        'news_badge': badge,
        'news_ticker': ticker,
        'news_source': source_name,
        'news_is_binance': bool(item.get('is_binance')),
        'news_bullets': [b.lstrip('- ').strip() for b in bullets],
        'human_review_required': False,
        'generated_by': 'auto_breaking_news',
        'approved_at': utc(),
        'image': None,
    }


def add_source_record(store, payload):
    if not isinstance(payload, dict) or set(payload) - {'title', 'summary', 'source_url', 'confirmation_url', 'verification'}:
        raise ValueError('Invalid news source record')
    if not all(isinstance(payload.get(k), str) and payload[k].strip() for k in ('title', 'summary', 'source_url')):
        raise ValueError('Title, summary and primary source URL required')
    for key in ('source_url', 'confirmation_url'):
        if payload.get(key):
            url = urlsplit(payload[key])
            if url.scheme != 'https' or not url.hostname or url.username or url.password:
                raise ValueError('Source records require HTTPS URLs without credentials')
    verification = payload.get('verification', 'unconfirmed')
    if verification not in ('verified', 'likely', 'unconfirmed', 'rumor'):
        raise ValueError('Invalid verification classification')
    if len(payload['summary']) > 5000:
        raise ValueError('Use an original summary, not a full third-party article')
    record = {**payload, 'verification': verification, 'verified_by': 'administrator', 'recorded_at': utc()}
    return store.insert('news', record, verification, fingerprint=digest(record))


class NewsMonitor:
    """Ultra-lean Binance Announcements + Breaking Crypto RSS monitor.

    Outbound/egress guardrails:
    - All poll timers, ETag/Last-Modified headers, 429 backoffs and seen hashes
      stay in process memory.
    - Polls ONLY during configured publishing hours (zero overnight traffic).
    - Writes to DB ONLY when a high-impact breaking item (score >= 65) qualifies
      for drafting under the daily news cap (default 3/day).
    """

    def __init__(self, settings, store, client):
        self.s, self.db, self.client = settings, store, client
        self._binance_next_at = 0.0
        self._rss_state = {}  # url -> {'next_at', 'etag', 'modified'}
        self._seen = None     # set of 12-char hashes loaded lazily once
        self._last_news_draft_at = 0.0

    def _auto_enabled(self):
        return os.getenv('DESK_AUTO_NEWS', 'true').strip().lower() not in ('0', 'false', 'no', 'off')

    def _daily_cap(self):
        try:
            return max(0, min(6, int(os.getenv('DESK_NEWS_DAILY_CAP', '3'))))
        except ValueError:
            return 3

    def _in_publishing_hours(self, now):
        hour = datetime.fromtimestamp(now, ZoneInfo(self.s.timezone)).hour
        return hour in self.s.publishing_hours

    def _day_key(self, now):
        return datetime.fromtimestamp(now, ZoneInfo(self.s.timezone)).date().isoformat()

    async def _ensure_seen_loaded(self):
        if self._seen is None:
            saved = await run_db(self.db, lambda: self.db.state('news_seen_v2', []))
            self._seen = list(saved)[-80:] if isinstance(saved, list) else []

    def _remember_seen(self, key):
        if key not in self._seen:
            self._seen.append(key)
            if len(self._seen) > 80:
                self._seen = self._seen[-80:]

    async def _fetch_binance_announcements(self, now):
        if now < self._binance_next_at:
            return []
        self._binance_next_at = now + 900  # 15 min interval
        items = []
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (compatible; SquareDesk/1.0)',
                'Accept': 'application/json',
            }
            response = await self.client.get(BINANCE_CMS_URL, headers=headers, timeout=12)
            if response.status_code == 429:
                self._binance_next_at = now + 4 * 3600
                return []
            if response.status_code != 200:
                return []
            data = response.json()
            catalogs = (data.get('data') or {}).get('catalogs') or []
            for cat in catalogs:
                cat_id = cat.get('catalogId')
                if cat_id not in BINANCE_PRIORITY_CATALOGS:
                    continue
                for art in (cat.get('articles') or [])[:6]:
                    title = _clean_text(art.get('title', ''))
                    code = str(art.get('code') or '').strip()
                    if not title or not code:
                        continue
                    rel_ms = art.get('releaseDate')
                    published_at = (float(rel_ms) / 1000.0) if rel_ms else now
                    score = score_news_item(
                        title, is_binance=True, catalog_id=cat_id, published_at=published_at, now=now
                    )
                    if score >= 65:
                        items.append({
                            'key': digest({'binance_code': code})[:12],
                            'title': title[:250],
                            'summary': title[:250],
                            'source_url': BINANCE_ARTICLE_BASE + code,
                            'source_name': 'Binance Official Announcement',
                            'published_at': published_at,
                            'is_binance': True,
                            'catalog_id': cat_id,
                            'score': score,
                        })
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            pass
        return items

    def _feed_list(self):
        feeds = []
        seen_urls = set()
        for url in self.s.news_feeds:
            host = (urlsplit(url).hostname or 'Crypto News').replace('www.', '').split('.')[0].title()
            feeds.append((host, url))
            seen_urls.add(url)
        for name, url in DEFAULT_BREAKING_FEEDS:
            if url not in seen_urls and len(feeds) < 4:
                feeds.append((name, url))
                seen_urls.add(url)
        return feeds

    async def _fetch_rss_breaking(self, now):
        items = []
        for source_name, url in self._feed_list():
            st = self._rss_state.setdefault(url, {'next_at': 0.0, 'etag': None, 'modified': None})
            if now < st['next_at']:
                continue
            st['next_at'] = now + 1800  # 30 min interval per feed
            headers = {'User-Agent': 'Mozilla/5.0 (compatible; SquareDesk/1.0)'}
            if st.get('etag'):
                headers['If-None-Match'] = st['etag']
            if st.get('modified'):
                headers['If-Modified-Since'] = st['modified']
            try:
                async with self.client.stream('GET', url, headers=headers, timeout=12) as response:
                    if response.status_code == 304:
                        continue
                    if response.status_code == 429:
                        st['next_at'] = now + 4 * 3600  # 4h backoff on 429
                        continue
                    if response.status_code != 200:
                        continue
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 262144:  # 256 KB strict cap for low outbound
                            break
                    st['etag'] = response.headers.get('etag')
                    st['modified'] = response.headers.get('last-modified')
                if b'<!DOCTYPE' in body.upper() or b'<!ENTITY' in body.upper():
                    continue
                root = ET.fromstring(body)
                for node in root.findall('./channel/item')[:12]:
                    title = _clean_text(node.findtext('title', ''))
                    link = (node.findtext('link', '') or '').strip()
                    if not title or urlsplit(link).scheme != 'https':
                        continue
                    published = node.findtext('pubDate')
                    at = None
                    if published:
                        try:
                            at = parsedate_to_datetime(published).timestamp()
                        except (TypeError, ValueError):
                            at = None
                    score = score_news_item(title, is_binance=False, published_at=at, now=now)
                    if score >= 65:
                        desc = _clean_text(node.findtext('description', ''))[:280]
                        items.append({
                            'key': digest({'link': link})[:12],
                            'title': title[:250],
                            'summary': desc or title[:250],
                            'source_url': link,
                            'source_name': source_name,
                            'published_at': at or now,
                            'is_binance': False,
                            'catalog_id': None,
                            'score': score,
                        })
            except (httpx.HTTPError, ValueError, ET.ParseError, TypeError):
                continue
        return items

    async def poll(self, desk=None):
        """Poll Binance Announcements + Breaking RSS with zero idle DB writes."""
        now = utc()
        if not self._auto_enabled() or self._daily_cap() <= 0:
            return []
        if not self._in_publishing_hours(now):
            return []

        await self._ensure_seen_loaded()
        candidates = []
        candidates.extend(await self._fetch_binance_announcements(now))
        candidates.extend(await self._fetch_rss_breaking(now))

        # Keep only unseen, highest-impact breaking items
        fresh = [c for c in candidates if c['key'] not in self._seen]
        if not fresh:
            return []

        # Sort by impact score desc, then newest first; pick at most 1 per cycle (quality > quantity)
        fresh.sort(key=lambda x: (-x['score'], -(x.get('published_at') or 0)))
        best = fresh[0]

        # Enforce 2h spacing between breaking news drafts unless Tier-1 Binance Listing/Delisting
        if best['score'] < 95 and (now - self._last_news_draft_at) < 7200:
            return []

        day = self._day_key(now)
        cap = self._daily_cap()

        def _commit_best():
            if self.db.state('paused', False) or self.db.state('emergency_stop', False):
                return None
            if self.db.budget_used(day, 'news_posts') >= cap:
                return None
            news_record = {
                'title': best['title'],
                'summary': best['summary'],
                'source_url': best['source_url'],
                'source_name': best['source_name'],
                'verification': 'verified',
                'verified_by': 'auto_breaking_wire',
                'recorded_at': now,
                'published_at': best['published_at'],
                'score': best['score'],
            }
            try:
                news_id = self.db.insert(
                    'news', news_record, 'verified',
                    fingerprint=digest({'news_url': best['source_url']})
                )
            except sqlite3.IntegrityError:
                self._remember_seen(best['key'])
                self.db.set('news_seen_v2', self._seen)
                return None

            draft = build_breaking_draft(best, news_id)
            auto_approve = (self.s.mode == 'automatic' and self.s.ai_auto_publish)
            if not auto_approve:
                draft['approved_at'] = None
                draft['human_review_required'] = True

            if desk is not None:
                errors = desk.content.checker.check(draft, now)
                dup = desk.content.checker.duplicate(draft)
                if dup:
                    errors.append(dup)
                if errors:
                    self._remember_seen(best['key'])
                    self.db.set('news_seen_v2', self._seen)
                    self.db.log('CONTENT', f'Breaking news skipped: {"; ".join(errors)}', news_id)
                    return None

            try:
                draft_id = self.db.insert(
                    'draft', draft, 'approved' if auto_approve else 'review',
                    fingerprint=digest({'breaking_news_id': news_id})
                )
            except sqlite3.IntegrityError:
                self._remember_seen(best['key'])
                self.db.set('news_seen_v2', self._seen)
                return None

            self.db.reserve_budget(day, 'news_posts', 1, cap)
            self._remember_seen(best['key'])
            self.db.set('news_seen_v2', self._seen)
            self.db.log(
                'CONTENT',
                f"Breaking news drafted (score={best['score']}, source={best['source_name']}, ticker=${draft['news_ticker']})",
                draft_id,
            )
            return draft_id

        draft_id = await run_db(self.db, _commit_best)
        if not draft_id:
            return []

        self._last_news_draft_at = now
        if desk is not None:
            try:
                await desk.automatic_image_async(draft_id)
            except Exception:
                pass
            try:
                desk.telegram.notify(
                    f"Breaking News Draft Ready [{best['source_name']}]:\n{best['title']}\nDraft ID: {draft_id}",
                    key='breaking-news:' + draft_id,
                )
            except Exception:
                pass
        return [draft_id]


def news_draft(store, checker, ident):
    row = store.get(ident)
    if not row or row['kind'] != 'news' or row['status'] != 'verified':
        raise ValueError('Verify the primary source and supply an original summary first')
    p = row['payload']
    if not p.get('summary'):
        raise ValueError('Provide an original administrator summary; feed text is never reposted')
    draft = {'title': p['title'], 'body': p['summary'] + '\n\nPrimary source: ' + p['source_url'],
             'category': 'news', 'priority': 90, 'risk': 'high', 'article': False,
             'news_id': ident, 'news_verification': 'verified', 'human_review_required': True,
             'generated_by': 'administrator_summary', 'approved_at': None, 'image': None}
    errors = checker.check(draft)
    duplicate = checker.duplicate(draft)
    if duplicate:
        errors.append(duplicate)
    if errors:
        raise ValueError('; '.join(errors))
    return store.insert('draft', draft, 'review', fingerprint=digest({'news_id': ident, 'summary': p['summary']}))
