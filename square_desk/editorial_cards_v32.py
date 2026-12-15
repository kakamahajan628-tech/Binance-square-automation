"""Post excerpts, breaking news wire cards, and original artwork."""
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageOps
import io
import re
from .models import digest, utc
from .visual_design import Canvas, FONT_PACK, font, save
from .editorial_inbox import card_binding, card_subtitle

VERSION = 'editorial-card-v32-1'


def recipe(draft):
    if draft.get('category') not in ('education', 'news', 'campaign', 'scenario_audit'):
        raise ValueError('Unsupported editorial card')
    text = re.sub(r'https?://\S+|(?<!\w)#[A-Za-z][A-Za-z0-9_]*', '', draft.get('body', ''))
    excerpts = [p.strip() for p in text.split('\n\n') if len(p.split()) >= 5][:3]
    selected = None
    if draft.get('category') == 'education':
        from .visual_art import catalog, source
        scores = []
        for asset in catalog():
            score = len(re.findall(asset['pattern'], draft['title'] + ' ' + text[:1200], re.I))
            if score:
                try:
                    source(asset['id'], asset['sha256'])
                except (ValueError, OSError):
                    continue
                scores.append((score, asset))
        if scores:
            selected = max(scores, key=lambda x: (x[0], digest([draft['title'], x[1]['id']])))[1]
    out = dict(
        version=VERSION,
        category=draft.get('category'),
        title=draft['title'],
        subtitle=card_subtitle(draft),
        excerpts=excerpts,
        binding=card_binding(draft),
        font_pack=FONT_PACK,
        as_of=utc(),
        asset_id=selected['id'] if selected else None,
        asset_sha256=selected['sha256'] if selected else None,
    )
    if draft.get('category') == 'news':
        out.update(
            news_badge=draft.get('news_badge') or 'BREAKING CRYPTO NEWS',
            news_ticker=draft.get('news_ticker') or 'BTC',
            news_source=draft.get('news_source') or 'Verified Crypto Wire',
            news_is_binance=bool(draft.get('news_is_binance')),
            news_bullets=list(draft.get('news_bullets') or [])[:3],
        )
    return out


def _render_breaking_news_card(saved, directory):
    is_binance = bool(saved.get('news_is_binance'))
    badge = str(saved.get('news_badge') or 'BREAKING CRYPTO NEWS').upper()
    is_alert = ('DELIST' in badge) or ('SECURITY' in badge)

    # High-contrast Obsidian Breaking Wire Palette
    bg = '#090D14'
    panel = '#111827'
    line = '#243247'
    if is_alert:
        accent = '#EF4444'
        badge_bg = '#7F1D1D'
        badge_fg = '#FEE2E2'
    elif is_binance:
        accent = '#F0B90B'
        badge_bg = '#422006'
        badge_fg = '#FEF08A'
    else:
        accent = '#F97316'
        badge_bg = '#431407'
        badge_fg = '#FFEDD5'

    c = Canvas(palette=(bg, panel, line, '#22C55E', '#EF4444', accent, '#38BDF8'))
    d = c.d

    # Top glowing accent stripe
    d.rectangle((0, 0, 1440, 14), fill=accent)

    # Subtle grid/wire framing line
    d.line((56, 134, 1384, 134), fill=line, width=2)

    # Left Breaking Badge Pill
    badge_font = font(24, 'bold')
    bw = int(d.textlength(badge, font=badge_font)) + 54
    d.rounded_rectangle((56, 48, 56 + bw, 106), radius=14, fill=badge_bg, outline=accent, width=2)
    d.ellipse((74, 68, 90, 84), fill=accent)
    c.text(102, 62, badge, 24, badge_fg, 'bold')

    # Ticker Pill right next to badge
    ticker_label = '$' + str(saved.get('news_ticker') or 'BTC').upper().lstrip('$')
    tw = int(d.textlength(ticker_label, font=font(26, 'mono'))) + 44
    tx = 56 + bw + 18
    d.rounded_rectangle((tx, 48, tx + tw, 106), radius=14, fill='#162235', outline='#38BDF8', width=2)
    c.text(tx + 22, 61, ticker_label, 26, '#E0F2FE', 'mono')

    # UTC Timestamp on top right
    ts = datetime.fromtimestamp(saved.get('as_of') or utc(), timezone.utc).strftime('%d %b %Y · %H:%M UTC')
    ts_w = int(d.textlength(ts, font=font(22, 'mono')))
    c.text(1384 - ts_w, 65, ts, 22, '#94A3B8', 'mono')

    # Hero Headline (Clean, massive, mobile-thumbnail readable)
    headline = str(saved['title'])
    for pfx in ('BREAKING: ', 'BINANCE: '):
        if headline.upper().startswith(pfx):
            headline = headline[len(pfx):].strip()
    end_y = c.wrap(56, 174, headline, 1328, 52, 3, color='#F8FAFC', role='bold')

    # Key Takeaway Cards
    bullets = [b for b in (saved.get('news_bullets') or []) if b]
    if not bullets:
        bullets = [p for p in (saved.get('excerpts') or []) if p][:2]
    cards = bullets[1:3] if len(bullets) >= 3 else bullets[:2]
    card_top = max(end_y + 38, 415)
    card_h = 152

    labels = ('MARKET IMPACT', 'TRADER DISCIPLINE')
    for idx, text_item in enumerate(cards):
        y0 = card_top + idx * (card_h + 22)
        if y0 + card_h > 790:
            break
        d.rounded_rectangle((56, y0, 1384, y0 + card_h), radius=18, fill=panel, outline=line, width=2)
        d.rectangle((56, y0 + 20, 64, y0 + card_h - 20), fill=accent if idx == 0 else '#38BDF8')
        c.text(86, y0 + 18, labels[idx] if idx < len(labels) else 'KEY CONTEXT', 19, accent if idx == 0 else '#38BDF8', 'bold')
        clean_bullet = re.sub(r'^(Event|Notice|Announcement|Headline|Update|Liquidity watch|Risk check|Flow watch|Volatility watch|Market impact|Trader focus):\s*', '', text_item, flags=re.I)
        c.wrap(86, y0 + 50, clean_bullet, 1265, 27, 3, color='#E2E8F0', role='regular')

    # Footer bar
    d.line((56, 812, 1384, 812), fill=line, width=2)
    src_text = 'SOURCE: ' + str(saved.get('news_source') or 'VERIFIED WIRE').upper()
    c.text(56, 834, src_text, 22, accent, 'bold')
    right_tag = 'BREAKING WIRE · NOT FINANCIAL ADVICE'
    rw = int(d.textlength(right_tag, font=font(20, 'mono')))
    c.text(1384 - rw, 836, right_tag, 20, '#64748B', 'mono')
    return save(c.image, directory)


def render(saved, directory):
    if saved.get('version') != VERSION or saved.get('font_pack') != FONT_PACK:
        raise ValueError('Editorial card resources changed')
    if saved.get('category') == 'news':
        return _render_breaking_news_card(saved, directory)
    c = Canvas()
    c.wrap(45, 38, saved['title'], 1340, 43, 3, role='bold')
    c.wrap(45, 180, saved['subtitle'], 1340, 23, 2, color=c.accent)
    if saved.get('asset_id'):
        from .visual_art import source
        with Image.open(io.BytesIO(source(saved['asset_id'], saved['asset_sha256']))) as original:
            image = ImageOps.contain(original.convert('RGB'), (440, 535), Image.Resampling.LANCZOS)
            c.image.paste(image, (950 + (440 - image.width) // 2, 275 + (535 - image.height) // 2))
        c.d = ImageDraw.Draw(c.image)
        width = 830
    else:
        width = 1300
    for i, paragraph in enumerate(saved['excerpts']):
        y = 280 + i * 170
        c.card((45, y, 65 + width, y + 145), outline=c.line)
        c.text(65, y + 12, 'From the post' if i == 0 else 'Further context' if i == 1 else 'Read with the full post', 19, c.accent, 'bold')
        c.wrap(65, y + 42, paragraph, width - 25, 24, 3)
    c.text(45, 845, 'Editorial excerpt · Read the full post for source, conditions and limitations', 22, c.muted)
    return save(c.image, directory)
