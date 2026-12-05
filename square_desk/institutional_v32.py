"""Pro Binance/TradingView-style data graphics: historical candles only, mobile-first."""
from datetime import datetime, timezone
from PIL import Image, ImageDraw
from .visual_design import Canvas, FONT_PACK, font as load_font, save
from .institutional_views import PALETTES, calculate, eligible, finite
from .analysis import ema

VERSION = 'institutional-v32-1'


def fmt_price(value):
    if not finite(value):
        return 'N/A'
    v = float(value)
    av = abs(v)
    if av >= 1000:
        return f'{v:,.1f}'
    if av >= 10:
        return f'{v:,.2f}'
    if av >= 1:
        return f'{v:.3f}'
    if av >= 0.01:
        return f'{v:.4f}'
    if av >= 0.0001:
        return f'{v:.6f}'
    return f'{v:.8f}'


def fmt_num(value, places=2):
    if not finite(value):
        return 'N/A'
    return f'{float(value):.{places}f}'


def fmt_pct(value):
    if not finite(value):
        return 'N/A'
    return f'{float(value):+.2f}%'


def hex_rgba(hex_color, alpha):
    h = hex_color.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def dashed_line(draw, x0, y, x1, color, dash=10, gap=7, width=2):
    x = x0
    while x < x1:
        draw.line((x, y, min(x + dash, x1), y), fill=color, width=width)
        x += dash + gap


def render(snapshot, m, directory, *, context):
    if context.get('renderer') != VERSION or context.get('font_pack') != FONT_PACK:
        raise ValueError('Versioned chart resources unavailable')
    engine = context.get('engine')
    if type(engine) is not int or type(context.get('palette', 1)) is not int:
        raise ValueError('Invalid chart context')
    if not eligible(engine, m, context):
        raise ValueError('Engine evidence unavailable')

    # Binance-native crisp dark palette with subtle per-palette accent variation
    pal = PALETTES[(context.get('palette', 1) - 1) % len(PALETTES)]
    c = Canvas(palette=('#0B0F17', '#131A26', '#223044', '#16C784', '#EA3943', '#F0B90B', pal[6]))
    a = calculate(snapshot, m, context)
    cs = snapshot.candles
    cl = [b.close for b in cs]
    visible = cs[-64:]
    tf_label = f'{snapshot.interval // 60}m'

    changes = context.get('changes') or {}
    chg_24h = changes.get('24h')
    if not finite(chg_24h) and len(cs) >= 97 and cs[-97].close > 0:
        chg_24h = (cs[-1].close - cs[-97].close) / cs[-97].close * 100.0
    elif not finite(chg_24h) and len(visible) >= 2 and visible[0].open > 0:
        chg_24h = (visible[-1].close - visible[0].open) / visible[0].open * 100.0
    trend_up = (chg_24h or 0) >= 0

    ema20 = ema(cl, 20)[-len(visible):]
    ema50 = ema(cl, 50)[-len(visible):]
    vwap_val = a.get('vwap')
    rv = m.get('relative_volume')
    rsi_val = m.get('rsi')

    # Factual structure tag (strictly derived from closed price vs EMA20/EMA50)
    if visible[-1].close > ema20[-1] > ema50[-1]:
        bias_text, bias_col = 'ABOVE EMA 20/50', c.up
    elif visible[-1].close < ema20[-1] < ema50[-1]:
        bias_text, bias_col = 'BELOW EMA 20/50', c.down
    else:
        bias_text, bias_col = 'CONSOLIDATING', c.accent

    # Subtle top accent bar
    c.d.rectangle((0, 0, 1440, 5), fill=c.accent)

    # --- Top Header ---
    pair = f'${snapshot.symbol} / {snapshot.quote}'
    c.text(44, 26, pair, 42, c.ink, 'bold')
    pair_w = int(c.d.textlength(pair, font=load_font(42, 'bold')))

    # Timeframe badge
    bx = 44 + pair_w + 18
    c.d.rounded_rectangle((bx, 33, bx + 74, 71), radius=10, fill=c.panel, outline=c.line, width=2)
    c.text(bx + 16, 40, tf_label, 21, c.accent, 'bold')

    # Structure badge
    sx = bx + 88
    sw = int(c.d.textlength(bias_text, font=load_font(17, 'bold'))) + 30
    c.d.rounded_rectangle((sx, 35, sx + sw, 69), radius=10, fill=c.panel, outline=bias_col, width=2)
    c.text(sx + 15, 43, bias_text, 17, bias_col, 'bold')

    # Right-aligned live price + 24h change badge
    price_str = fmt_price(m['price'])
    pct_str = fmt_pct(chg_24h)
    pct_color = c.up if trend_up else c.down
    pct_w = int(c.d.textlength(pct_str, font=load_font(24, 'mono'))) + 32
    px_right = 1396
    c.d.rounded_rectangle((px_right - pct_w, 30, px_right, 74), radius=12, fill=c.panel, outline=pct_color, width=2)
    c.text(px_right - pct_w + 16, 39, pct_str, 24, pct_color, 'mono')

    price_w = c.d.textlength(price_str, font=load_font(40, 'mono'))
    c.text(int(px_right - pct_w - 22 - price_w), 28, price_str, 40, c.ink, 'mono')

    # --- 4 Pro KPI Cards (with visual RSI gauge) ---
    card_y, card_h, card_w = 96, 76, 326
    kpis = (
        ('24h Change', pct_str, pct_color, None),
        ('Relative Volume', (fmt_num(rv, 2) + 'x') if finite(rv) else 'N/A', c.accent if finite(rv) and rv >= 2 else c.ink, 'Vol vs avg' if finite(rv) else None),
        ('RSI (14)', fmt_num(rsi_val, 1), c.down if finite(rsi_val) and rsi_val >= 70 else c.up if finite(rsi_val) and rsi_val <= 30 else c.ink, 'rsi_bar'),
        ('Rolling VWAP', fmt_price(vwap_val), c.up if finite(vwap_val) and m['price'] >= vwap_val else c.down if finite(vwap_val) else c.ink,
         ('Price above VWAP' if m['price'] >= vwap_val else 'Price below VWAP') if finite(vwap_val) else None),
    )
    for i, (label, val, val_col, extra) in enumerate(kpis):
        kx = 44 + i * 342
        border = val_col if i == 0 or (i == 1 and finite(rv) and rv >= 2) else c.line
        c.card((kx, card_y, kx + card_w, card_y + card_h), outline=border)
        c.text(kx + 16, card_y + 10, label, 16, c.muted)
        c.text(kx + 16, card_y + 34, val, 26, val_col, 'mono')
        if extra == 'rsi_bar' and finite(rsi_val):
            bx0, by0, bx1 = kx + 148, card_y + 44, kx + card_w - 18
            c.d.rounded_rectangle((bx0, by0, bx1, by0 + 10), radius=5, fill=c.line)
            frac = max(0.0, min(1.0, float(rsi_val) / 100.0))
            dot_x = bx0 + frac * (bx1 - bx0)
            c.d.rounded_rectangle((bx0, by0, max(bx0 + 6, dot_x), by0 + 10), radius=5, fill=c.secondary)
            c.d.ellipse((dot_x - 6, by0 - 1, dot_x + 6, by0 + 11), fill=c.ink)
            c.text(bx0, card_y + 20, '30', 13, c.muted, 'mono')
            c.text(bx1 - 18, card_y + 20, '70', 13, c.muted, 'mono')
        elif isinstance(extra, str):
            ew = c.d.textlength(extra, font=load_font(15, 'regular'))
            c.text(int(kx + card_w - 16 - ew), card_y + 43, extra, 15, c.muted)

    # --- Full-Width Main Chart Card ---
    c.card((44, 190, 1396, 826), outline=c.line)
    x0, x1 = 72, 1216
    py0, py1 = 250, 622
    vy0, vy1 = 656, 768

    # Compact legend at top-left of chart card
    lx = 72
    for label, col in (('EMA 20', c.secondary), ('EMA 50', c.accent), ('Resistance Zone', c.down), ('Support Zone', c.up)):
        c.d.rounded_rectangle((lx, 212, lx + 16, 222), radius=3, fill=col)
        c.text(lx + 24, 206, label, 17, c.muted)
        lx += int(c.d.textlength(label, font=load_font(17, 'regular'))) + 48

    # Price bounds
    lo = min(min(b.low for b in visible), min(ema20), min(ema50))
    hi = max(max(b.high for b in visible), max(ema20), max(ema50))
    res_v = m.get('resistance')
    sup_v = m.get('support')
    candle_span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    if finite(res_v) and res_v <= hi + candle_span * 0.35:
        hi = max(hi, res_v)
    if finite(sup_v) and sup_v >= lo - candle_span * 0.35:
        lo = min(lo, sup_v)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    lo -= span * 0.10
    hi += span * 0.11

    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    step = (x1 - x0) / len(visible)

    # Translucent RGBA overlay for EMA trend cloud + Supply/Demand zones
    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Shaded Resistance & Support zones
    zone_h = 10
    if finite(res_v) and lo <= res_v <= hi:
        ry = py(res_v)
        od.rectangle((x0, max(py0, ry - zone_h), x1, min(py1, ry + zone_h)), fill=hex_rgba(c.down, 32))
    if finite(sup_v) and lo <= sup_v <= hi:
        sy = py(sup_v)
        od.rectangle((x0, max(py0, sy - zone_h), x1, min(py1, sy + zone_h)), fill=hex_rgba(c.up, 32))

    # Translucent EMA 20/50 trend cloud
    pts20 = [(x0 + (i + 0.5) * step, py(v)) for i, v in enumerate(ema20)]
    pts50 = [(x0 + (i + 0.5) * step, py(v)) for i, v in enumerate(ema50)]
    for i in range(len(visible) - 1):
        bull_seg = (ema20[i] + ema20[i + 1]) >= (ema50[i] + ema50[i + 1])
        poly = [pts20[i], pts20[i + 1], pts50[i + 1], pts50[i]]
        od.polygon(poly, fill=hex_rgba(c.up if bull_seg else c.down, 28))

    # Composite translucent layers onto RGB canvas
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    # Horizontal grid lines (Y-axis labels drawn after pill placement)
    grid_ticks = []
    for j in range(5):
        gy = py0 + j * (py1 - py0) / 4
        gv = hi - j * (hi - lo) / 4
        c.d.line((x0, gy, x1, gy), fill=c.line, width=1)
        grid_ticks.append((gy, fmt_price(gv)))

    # Support & Resistance dashed lines
    level_tags = []
    if finite(res_v) and lo <= res_v <= hi:
        ry = py(res_v)
        dashed_line(c.d, x0, ry, x1, c.down)
        level_tags.append((ry, 'R ' + fmt_price(res_v), c.down, c.ink))
    if finite(sup_v) and lo <= sup_v <= hi:
        sy = py(sup_v)
        dashed_line(c.d, x0, sy, x1, c.up)
        level_tags.append((sy, 'S ' + fmt_price(sup_v), c.up, c.bg))

    # EMA 20 & EMA 50 crisp lines
    if len(pts50) > 1:
        c.d.line(pts50, fill=c.accent, width=2)
    if len(pts20) > 1:
        c.d.line(pts20, fill=c.secondary, width=2)

    # Candlesticks + Volume bars + Avg Volume line
    vols = [b.volume for b in visible]
    max_vol = max(vols, default=1) or 1
    avg_vol = sum(vols) / max(1, len(vols))
    body_half = max(3, int(step * 0.34))
    c.d.line((x0, vy0 - 10, x1, vy0 - 10), fill=c.line, width=1)
    c.text(x0, vy0 - 6, 'Volume', 16, c.muted)

    for i, b in enumerate(visible):
        cx = x0 + (i + 0.5) * step
        col = c.up if b.close >= b.open else c.down
        c.d.line((cx, py(b.high), cx, py(b.low)), fill=col, width=2)
        top = min(py(b.open), py(b.close))
        bot = max(py(b.open), py(b.close))
        if bot - top < 2:
            bot = top + 2
        c.d.rectangle((cx - body_half, top, cx + body_half, bot), fill=col)
        vh = max(2, (b.volume / max_vol) * (vy1 - vy0 - 16))
        c.d.rectangle((cx - body_half, vy1 - vh, cx + body_half, vy1), fill=col)

    # Avg volume dashed reference line
    avg_vy = vy1 - (avg_vol / max_vol) * (vy1 - vy0 - 16)
    dashed_line(c.d, x0, avg_vy, x1, c.muted, dash=6, gap=6, width=1)
    c.text(x1 + 14, avg_vy - 9, 'Avg Vol', 15, c.muted, 'mono')

    # Swing High & Swing Low auto-callouts on visible candles
    hi_i = max(range(len(visible)), key=lambda i: visible[i].high)
    lo_i = min(range(len(visible)), key=lambda i: visible[i].low)
    hx = x0 + (hi_i + 0.5) * step
    hy = py(visible[hi_i].high)
    htxt = 'High ' + fmt_price(visible[hi_i].high)
    hw = c.d.textlength(htxt, font=load_font(15, 'mono'))
    c.text(int(max(x0, min(x1 - hw, hx - hw / 2))), max(py0 - 16, hy - 22), htxt, 15, c.up, 'mono')

    lx_pos = x0 + (lo_i + 0.5) * step
    ly = py(visible[lo_i].low)
    ltxt = 'Low ' + fmt_price(visible[lo_i].low)
    lw = c.d.textlength(ltxt, font=load_font(15, 'mono'))
    c.text(int(max(x0, min(x1 - lw, lx_pos - lw / 2))), min(py1 - 16, ly + 6), ltxt, 15, c.down, 'mono')

    # Latest close line + collision-free right-axis tags
    last_y = py(visible[-1].close)
    dashed_line(c.d, x0, last_y, x1, c.accent, dash=5, gap=5, width=1)
    level_tags.append((last_y, fmt_price(visible[-1].close), c.accent, c.bg))
    level_tags.sort(key=lambda t: t[0])
    placed = []
    for raw_y, text, bg_col, fg_col in level_tags:
        ty = max(py0 + 14, min(py1 - 14, raw_y))
        if placed and ty - placed[-1][0] < 34:
            ty = placed[-1][0] + 34
        placed.append([ty, text, bg_col, fg_col])
    for idx in range(len(placed) - 1, -1, -1):
        if placed[idx][0] > py1 - 14:
            placed[idx][0] = py1 - 14
        if idx > 0 and placed[idx][0] - placed[idx - 1][0] < 34:
            placed[idx - 1][0] = placed[idx][0] - 34

    for gy, glabel in grid_ticks:
        if all(abs(gy - ty) >= 26 for ty, *_ in placed):
            c.text(x1 + 14, gy - 11, glabel, 18, c.muted, 'mono')
    for ty, text, bg_col, fg_col in placed:
        c.d.rounded_rectangle((x1 + 8, ty - 14, 1384, ty + 14), radius=7, fill=bg_col)
        c.text(x1 + 16, ty - 10, text, 17, fg_col, 'mono')

    # Clean X-axis UTC timestamps
    tick_count = 5
    for k in range(tick_count):
        idx = min(len(visible) - 1, int(k * (len(visible) - 1) / (tick_count - 1)))
        tx = x0 + (idx + 0.5) * step
        ts = datetime.fromtimestamp(visible[idx].end, timezone.utc).strftime('%H:%M')
        tw = c.d.textlength(ts, font=load_font(17, 'mono'))
        c.text(int(max(x0, min(x1 - tw, tx - tw / 2))), 782, ts + ' UTC' if k == tick_count - 1 else ts, 17, c.muted, 'mono')

    # Clean 1-line footer
    c.text(44, 850, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} closed candles ({len(visible)} bars)', 20, c.muted)
    return save(c.image, directory)
