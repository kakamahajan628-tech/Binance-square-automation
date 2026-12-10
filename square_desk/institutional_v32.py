"""8-Format Layman-Friendly Pro Binance Square Charts: 100% factual OHLCV, zero jargon."""
from datetime import datetime, timezone
import math
from PIL import Image, ImageDraw
from .visual_design import Canvas, FONT_PACK, font as load_font, save
from .institutional_views import calculate, eligible, finite
from .analysis import ema

VERSION = 'institutional-v32-1'

UP_COL = '#00D98B'
DOWN_COL = '#FF4D6A'
ACCENT_COL = '#F0B90B'
SEC_COL = '#38BDF8'
PANEL_COL = '#111824'
CARD_BG = '#0D1420'
LINE_COL = '#223047'
INK_COL = '#F8FAFC'
MUTED_COL = '#94A3B8'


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


def fmt_pct(value, places=2):
    if not finite(value):
        return 'N/A'
    return f'{float(value):+.{places}f}%'


def hex_rgb(h):
    h = h.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def hex_rgba(h, alpha):
    r, g, b = hex_rgb(h)
    return (r, g, b, alpha)


def dashed_line(draw, x0, y, x1, color, dash=10, gap=6, width=2):
    x = x0
    while x < x1:
        draw.line((x, y, min(x + dash, x1), y), fill=color, width=width)
        x += dash + gap


def gradient_bg(width, height, top_col, bot_col, glow_col, glow_center=(1180, 110), glow_radius=620):
    tr, tg, tb = hex_rgb(top_col)
    br, bg_, bb = hex_rgb(bot_col)
    gr, gg, gb = hex_rgb(glow_col)
    sw, sh = width // 4, height // 4
    img = Image.new('RGB', (sw, sh))
    px = img.load()
    gx, gy = glow_center[0] / 4.0, glow_center[1] / 4.0
    rad = glow_radius / 4.0
    for y in range(sh):
        t = y / max(1, sh - 1)
        base_r = tr + (br - tr) * t
        base_g = tg + (bg_ - tg) * t
        base_b = tb + (bb - tb) * t
        dy2 = (y - gy) ** 2
        for x in range(sw):
            dist = math.sqrt((x - gx) ** 2 + dy2)
            glow = max(0.0, 1.0 - dist / rad) ** 2 * 0.28
            px[x, y] = (
                int(min(255, base_r + (gr - base_r) * glow)),
                int(min(255, base_g + (gg - base_g) * glow)),
                int(min(255, base_b + (gb - base_b) * glow)),
            )
    return img.resize((width, height), Image.Resampling.BILINEAR)


def _init_canvas(mood_col):
    c = Canvas(palette=('#080C14', PANEL_COL, LINE_COL, UP_COL, DOWN_COL, ACCENT_COL, SEC_COL))
    c.image = gradient_bg(1440, 900, '#0C1322', '#060910', mood_col)
    c.d = ImageDraw.Draw(c.image)
    c.d.rectangle((0, 0, 1440, 6), fill=mood_col)
    return c


def _draw_header(c, snapshot, tf_label, hero_tag, hero_col, price, chg_24h, mood_col):
    ticker = f'${snapshot.symbol}'
    c.text(46, 22, ticker, 58, INK_COL, 'bold')
    tw = int(c.d.textlength(ticker, font=load_font(58, 'bold')))
    c.text(46 + tw + 12, 46, f'/ {snapshot.quote}', 28, MUTED_COL, 'bold')
    qw = int(c.d.textlength(f'/ {snapshot.quote}', font=load_font(28, 'bold')))

    bx = 46 + tw + 12 + qw + 20
    c.d.rounded_rectangle((bx, 40, bx + 76, 78), radius=10, fill='#162033', outline=LINE_COL, width=2)
    c.text(bx + 17, 47, tf_label, 21, ACCENT_COL, 'bold')

    hx = bx + 90
    hw_tag = int(c.d.textlength(hero_tag, font=load_font(19, 'bold'))) + 36
    c.d.rounded_rectangle((hx, 40, hx + hw_tag, 78), radius=10, fill='#162033', outline=hero_col, width=2)
    c.text(hx + 18, 48, hero_tag, 19, hero_col, 'bold')

    pct_str = fmt_pct(chg_24h)
    pct_w = int(c.d.textlength(pct_str, font=load_font(30, 'mono'))) + 36
    rx = 1394
    c.d.rounded_rectangle((rx - pct_w, 28, rx, 82), radius=14, fill=mood_col)
    c.text(rx - pct_w + 18, 38, pct_str, 30, '#071018', 'mono')

    price_str = fmt_price(price)
    pw = int(c.d.textlength(price_str, font=load_font(50, 'mono')))
    c.text(rx - pct_w - 26 - pw, 25, price_str, 50, INK_COL, 'mono')


def _place_axis_tags(c, x1, py0, py1, grid_ticks, level_tags, right_edge=1384):
    level_tags.sort(key=lambda t: t[0])
    placed = []
    for raw_y, text, bg_col, fg_col in level_tags:
        ty = max(py0 + 16, min(py1 - 16, raw_y))
        if placed and ty - placed[-1][0] < 36:
            ty = placed[-1][0] + 36
        placed.append([ty, text, bg_col, fg_col])
    for idx in range(len(placed) - 1, -1, -1):
        if placed[idx][0] > py1 - 16:
            placed[idx][0] = py1 - 16
        if idx > 0 and placed[idx][0] - placed[idx - 1][0] < 36:
            placed[idx - 1][0] = placed[idx][0] - 36
    for gy, glabel in grid_ticks:
        if all(abs(gy - ty) >= 28 for ty, *_ in placed):
            c.text(x1 + 14, gy - 11, glabel, 18, MUTED_COL, 'mono')
    for ty, text, bg_col, fg_col in placed:
        c.d.rounded_rectangle((x1 + 8, ty - 15, right_edge, ty + 15), radius=8, fill=bg_col)
        c.text(x1 + 16, ty - 10, text, 17, fg_col, 'mono')


def _draw_bottom_stats(c, rsi_val, rv, vwap_val, price, by=762):
    bh, bw = 84, 438
    # Card 1: Layman Heat Meter (RSI)
    c.card((44, by, 44 + bw, by + bh), fill=PANEL_COL, outline=LINE_COL)
    rsi_state = 'HEATED' if finite(rsi_val) and rsi_val >= 70 else 'COOLED OFF' if finite(rsi_val) and rsi_val <= 30 else 'BALANCED'
    rsi_col = DOWN_COL if rsi_state == 'HEATED' else UP_COL if rsi_state == 'COOLED OFF' else SEC_COL
    c.text(62, by + 12, 'HEAT METER (RSI)', 15, MUTED_COL, 'bold')
    c.text(62, by + 38, f'{rsi_val:.0f}' if finite(rsi_val) else 'N/A', 30, rsi_col, 'mono')
    c.text(132, by + 46, rsi_state, 16, rsi_col, 'bold')
    if finite(rsi_val):
        gx0, gy0, gx1 = 278, by + 46, 44 + bw - 20
        c.d.rounded_rectangle((gx0, gy0, gx1, gy0 + 12), radius=6, fill='#1E293B')
        dot_x = gx0 + max(0.0, min(1.0, float(rsi_val) / 100.0)) * (gx1 - gx0)
        c.d.rounded_rectangle((gx0, gy0, max(gx0 + 8, dot_x), gy0 + 12), radius=6, fill=rsi_col)
        c.d.ellipse((dot_x - 7, gy0 - 1, dot_x + 7, gy0 + 13), fill=INK_COL)
        c.text(gx0, by + 22, 'Cool', 13, MUTED_COL)
        c.text(gx1 - 24, by + 22, 'Hot', 13, MUTED_COL)

    # Card 2: Trading Activity (Relative Volume)
    x2 = 44 + bw + 23
    rv_high = finite(rv) and rv >= 2.0
    rv_col = ACCENT_COL if rv_high else INK_COL
    c.card((x2, by, x2 + bw, by + bh), fill=PANEL_COL, outline=ACCENT_COL if rv_high else LINE_COL)
    c.text(x2 + 18, by + 12, 'TRADING ACTIVITY', 15, MUTED_COL, 'bold')
    c.text(x2 + 18, by + 38, f'{rv:.1f}x' if finite(rv) else 'N/A', 30, rv_col, 'mono')
    rv_lbl = 'BIG VOLUME SPIKE' if rv_high else 'NORMAL ACTIVITY'
    c.text(x2 + 145, by + 46, rv_lbl, 16, rv_col if rv_high else MUTED_COL, 'bold')

    # Card 3: Average Paid Price (VWAP)
    x3 = x2 + bw + 23
    vwap_col = UP_COL if finite(vwap_val) and price >= vwap_val else DOWN_COL if finite(vwap_val) else INK_COL
    c.card((x3, by, x3 + bw, by + bh), fill=PANEL_COL, outline=LINE_COL)
    c.text(x3 + 18, by + 12, '24H AVERAGE PRICE', 15, MUTED_COL, 'bold')
    c.text(x3 + 18, by + 38, fmt_price(vwap_val), 30, vwap_col, 'mono')
    if finite(vwap_val) and vwap_val > 0:
        vdiff = (price - vwap_val) / vwap_val * 100.0
        vtxt = f'{"Above" if vdiff >= 0 else "Below"} by {abs(vdiff):.1f}%'
        vw = int(c.d.textlength(vtxt, font=load_font(16, 'bold')))
        c.text(x3 + bw - 18 - vw, by + 46, vtxt, 16, vwap_col, 'bold')


# =====================================================================
# FORMAT 1: HERO PRICE & KEY LEVELS (CEILING / FLOOR / VOLUME)
# =====================================================================
def _render_hero_candles(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)
    res_v, sup_v = m.get('resistance'), m.get('support')

    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1, vy0, vy1 = 74, 1206, 166, 560, 590, 692

    lx = 74
    for label, col in (('Fast Trend', SEC_COL), ('Slow Trend', ACCENT_COL), ('Ceiling (Res)', DOWN_COL), ('Floor (Sup)', UP_COL)):
        c.d.rounded_rectangle((lx, 130, lx + 18, 140), radius=3, fill=col)
        c.text(lx + 26, 124, label, 18, MUTED_COL, 'bold')
        lx += int(c.d.textlength(label, font=load_font(18, 'bold'))) + 44

    dist_parts = []
    if finite(res_v) and price > 0:
        dist_parts.append(f'Ceiling {(res_v - price) / price * 100.0:+.1f}%')
    if finite(sup_v) and price > 0:
        dist_parts.append(f'Floor {(sup_v - price) / price * 100.0:+.1f}%')
    if dist_parts:
        dtxt = '   |   '.join(dist_parts)
        c.text(x1 - int(c.d.textlength(dtxt, font=load_font(17, 'mono'))), 126, dtxt, 17, MUTED_COL, 'mono')

    lo = min(min(b.low for b in visible), min(ema20), min(ema50))
    hi = max(max(b.high for b in visible), max(ema20), max(ema50))
    cspan = hi - lo or max(abs(hi) * 0.001, 1e-6)
    if finite(res_v) and res_v <= hi + cspan * 0.35:
        hi = max(hi, res_v)
    if finite(sup_v) and sup_v >= lo - cspan * 0.35:
        lo = min(lo, sup_v)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    lo -= span * 0.11
    hi += span * 0.12
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    step = (x1 - x0) / len(visible)

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    if finite(res_v) and lo <= res_v <= hi:
        od.rectangle((x0, max(py0, py(res_v) - 13), x1, min(py1, py(res_v) + 13)), fill=hex_rgba(DOWN_COL, 42))
    if finite(sup_v) and lo <= sup_v <= hi:
        od.rectangle((x0, max(py0, py(sup_v) - 13), x1, min(py1, py(sup_v) + 13)), fill=hex_rgba(UP_COL, 42))
    close_pts = [(x0 + (i + 0.5) * step, py(b.close)) for i, b in enumerate(visible)]
    od.polygon([(close_pts[0][0], py1)] + close_pts + [(close_pts[-1][0], py1)], fill=hex_rgba(mood_col, 16))
    pts20 = [(x0 + (i + 0.5) * step, py(v)) for i, v in enumerate(ema20)]
    pts50 = [(x0 + (i + 0.5) * step, py(v)) for i, v in enumerate(ema50)]
    for i in range(len(visible) - 1):
        bull = (ema20[i] + ema20[i + 1]) >= (ema50[i] + ema50[i + 1])
        od.polygon([pts20[i], pts20[i + 1], pts50[i + 1], pts50[i]], fill=hex_rgba(UP_COL if bull else DOWN_COL, 38))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    grid_ticks = []
    for j in range(5):
        gy = py0 + j * (py1 - py0) / 4
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, fmt_price(hi - j * (hi - lo) / 4)))

    level_tags = []
    if finite(res_v) and lo <= res_v <= hi:
        dashed_line(c.d, x0, py(res_v), x1, DOWN_COL, dash=12, gap=6, width=2)
        level_tags.append((py(res_v), 'R ' + fmt_price(res_v), DOWN_COL, INK_COL))
    if finite(sup_v) and lo <= sup_v <= hi:
        dashed_line(c.d, x0, py(sup_v), x1, UP_COL, dash=12, gap=6, width=2)
        level_tags.append((py(sup_v), 'S ' + fmt_price(sup_v), UP_COL, '#071018'))

    if len(pts50) > 1:
        c.d.line(pts50, fill=ACCENT_COL, width=3)
    if len(pts20) > 1:
        c.d.line(pts20, fill=SEC_COL, width=3)

    vols = [b.volume for b in visible]
    max_vol = max(vols, default=1) or 1
    avg_vol = sum(vols) / max(1, len(vols))
    max_vol_i = max(range(len(visible)), key=lambda i: visible[i].volume)
    bh_w = max(5, int(step * 0.36))
    c.d.line((x0, vy0 - 12, x1, vy0 - 12), fill=LINE_COL, width=1)
    c.text(x0, vy0 - 8, 'TRADING VOLUME', 15, MUTED_COL, 'bold')

    for i, b in enumerate(visible):
        cx = x0 + (i + 0.5) * step
        col = UP_COL if b.close >= b.open else DOWN_COL
        c.d.line((cx, py(b.high), cx, py(b.low)), fill=col, width=2)
        top, bot = min(py(b.open), py(b.close)), max(py(b.open), py(b.close))
        c.d.rounded_rectangle((cx - bh_w, top, cx + bh_w, max(top + 3, bot)), radius=2, fill=col)
        vh = max(3, (b.volume / max_vol) * (vy1 - vy0 - 18))
        vcol = ACCENT_COL if i == max_vol_i and b.volume >= avg_vol * 1.8 else col
        c.d.rounded_rectangle((cx - bh_w, vy1 - vh, cx + bh_w, vy1), radius=2, fill=vcol)

    avg_vy = vy1 - (avg_vol / max_vol) * (vy1 - vy0 - 18)
    dashed_line(c.d, x0, avg_vy, x1, MUTED_COL, dash=6, gap=6, width=1)
    c.text(x1 + 14, avg_vy - 9, 'Avg Vol', 15, MUTED_COL, 'mono')

    hi_i = max(range(len(visible)), key=lambda i: visible[i].high)
    lo_i = min(range(len(visible)), key=lambda i: visible[i].low)
    for idx_m, is_hi in ((hi_i, True), (lo_i, False)):
        mx = x0 + (idx_m + 0.5) * step
        my = py(visible[idx_m].high if is_hi else visible[idx_m].low)
        mtxt = ('HIGH ' if is_hi else 'LOW ') + fmt_price(visible[idx_m].high if is_hi else visible[idx_m].low)
        mw = int(c.d.textlength(mtxt, font=load_font(15, 'mono'))) + 16
        mbx = int(max(x0, min(x1 - mw, mx - mw / 2)))
        mby = int(max(py0 - 8, my - 30)) if is_hi else int(min(py1 - 24, my + 8))
        mc = UP_COL if is_hi else DOWN_COL
        c.d.rounded_rectangle((mbx, mby, mbx + mw, mby + 24), radius=6, fill='#0B121E', outline=mc, width=1)
        c.text(mbx + 8, mby + 4, mtxt, 15, mc, 'mono')

    last_x, last_y = x0 + (len(visible) - 0.5) * step, py(visible[-1].close)
    dashed_line(c.d, x0, last_y, x1, ACCENT_COL, dash=5, gap=5, width=2)
    c.d.ellipse((last_x - 6, last_y - 6, last_x + 6, last_y + 6), fill=ACCENT_COL, outline=INK_COL, width=2)
    level_tags.append((last_y, fmt_price(visible[-1].close), ACCENT_COL, '#071018'))
    _place_axis_tags(c, x1, py0, py1, grid_ticks, level_tags)

    for k in range(5):
        idx = min(len(visible) - 1, int(k * (len(visible) - 1) / 4))
        tx = x0 + (idx + 0.5) * step
        ts = datetime.fromtimestamp(visible[idx].end, timezone.utc).strftime('%H:%M') + (' UTC' if k == 4 else '')
        tsw = c.d.textlength(ts, font=load_font(17, 'mono'))
        c.text(int(max(x0, min(x1 - tsw, tx - tsw / 2))), 706, ts, 17, MUTED_COL, 'mono')

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} closed candles · 48 bars', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 2: WHO IS WINNING TODAY? (COIN BATTLE)
# =====================================================================
def _render_versus_battle(snapshot, context, tf_label):
    curves = context['peer_curves'][:3]
    ranked = sorted(curves, key=lambda p: p['indexed'][-1] - 100.0, reverse=True)
    leader_chg = ranked[0]['indexed'][-1] - 100.0
    mood_col = UP_COL if leader_chg >= 0 else DOWN_COL
    c = _init_canvas(mood_col)

    vs_title = '  vs  '.join('$' + p['symbol'] for p in ranked)
    c.text(46, 26, vs_title, 48, INK_COL, 'bold')
    badge = 'WHO IS WINNING TODAY?'
    bw = int(c.d.textlength(badge, font=load_font(19, 'bold'))) + 36
    c.d.rounded_rectangle((1394 - bw, 34, 1394, 74), radius=12, fill='#162033', outline=ACCENT_COL, width=2)
    c.text(1394 - bw + 18, 43, badge, 19, ACCENT_COL, 'bold')

    palette_cols = (UP_COL, SEC_COL, ACCENT_COL)
    cw = (1352 - 23 * (len(ranked) - 1)) // max(1, len(ranked))
    for i, p in enumerate(ranked):
        kx = 44 + i * (cw + 23)
        col = palette_cols[i % len(palette_cols)]
        pct = p['indexed'][-1] - 100.0
        pcol = UP_COL if pct >= 0 else DOWN_COL
        c.card((kx, 102, kx + cw, 198), fill=PANEL_COL, outline=col if i == 0 else LINE_COL)
        c.d.rounded_rectangle((kx + 18, 120, kx + 76, 156), radius=8, fill=col)
        c.text(kx + 31, 126, f'#{i + 1}', 22, '#071018', 'bold')
        c.text(kx + 92, 118, '$' + p['symbol'], 34, INK_COL, 'bold')
        pstr = f'{pct:+.2f}%'
        pw = int(c.d.textlength(pstr, font=load_font(32, 'mono')))
        c.text(kx + cw - 20 - pw, 120, pstr, 32, pcol, 'mono')
        c.text(kx + 92, 162, 'Strongest mover' if i == 0 else f'{pct - leader_chg:+.2f}% behind #1', 16, MUTED_COL)

    c.card((44, 218, 1396, 826), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1 = 78, 1226, 268, 766
    all_pct = [v - 100.0 for p in ranked for v in p['indexed']]
    lo, hi = min(all_pct + [0.0]), max(all_pct + [0.0])
    span = hi - lo or 1.0
    lo -= span * 0.12
    hi += span * 0.12
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)

    grid_ticks = []
    for j in range(5):
        gy = py0 + j * (py1 - py0) / 4
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, f'{hi - j * (hi - lo) / 4:+.1f}%'))
    zy = py(0.0)
    dashed_line(c.d, x0, zy, x1, MUTED_COL, dash=8, gap=6, width=2)

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    l_vals = [v - 100.0 for v in ranked[0]['indexed']]
    l_pts = [(x0 + i * (x1 - x0) / max(1, len(l_vals) - 1), py(v)) for i, v in enumerate(l_vals)]
    od.polygon([(l_pts[0][0], zy)] + l_pts + [(l_pts[-1][0], zy)], fill=hex_rgba(palette_cols[0], 26))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    level_tags = []
    for i in range(len(ranked) - 1, -1, -1):
        p = ranked[i]
        col = palette_cols[i % len(palette_cols)]
        vals = [v - 100.0 for v in p['indexed']]
        pts = [(x0 + j * (x1 - x0) / max(1, len(vals) - 1), py(v)) for j, v in enumerate(vals)]
        if len(pts) > 1:
            c.d.line(pts, fill=col, width=5 if i == 0 else 3)
        ex, ey = pts[-1]
        c.d.ellipse((ex - 6, ey - 6, ex + 6, ey + 6), fill=col, outline=INK_COL, width=2)
        level_tags.append((ey, f"{p['symbol']} {vals[-1]:+.1f}%", col, '#071018'))

    _place_axis_tags(c, x1, py0, py1, grid_ticks, level_tags)
    c.text(78, 784, 'All coins start at 0.0% on the same time window so you can see who moved faster', 17, MUTED_COL)
    c.text(46, 854, f'{snapshot.source} spot · {tf_label} head-to-head comparison', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 3: LEVELS TO WATCH (ZOOMED CANDLES + LAYMAN LEVEL LADDER)
# =====================================================================
def _render_levels_radar(snapshot, m, a, cs, ema20, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'LEVELS TO WATCH', ACCENT_COL, price, chg_24h, mood_col)

    visible = cs[-28:]
    e20 = ema20[-len(visible):]
    res_v, sup_v, vwap_val = m.get('resistance'), m.get('support'), a.get('vwap')
    res24, sup24 = m.get('resistance_24h'), m.get('support_24h')

    c.card((44, 108, 926, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1 = 72, 888, 162, 686
    c.text(72, 124, f'RECENT PRICE ACTION  ·  LAST {len(visible)} CANDLES', 18, MUTED_COL, 'bold')

    lo = min(min(b.low for b in visible), min(e20))
    hi = max(max(b.high for b in visible), max(e20))
    cspan = hi - lo or max(abs(hi) * 0.001, 1e-6)
    if finite(res_v) and res_v <= hi + cspan * 0.35:
        hi = max(hi, res_v)
    if finite(sup_v) and sup_v >= lo - cspan * 0.35:
        lo = min(lo, sup_v)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    lo -= span * 0.10
    hi += span * 0.10
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    step = (x1 - x0) / len(visible)

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    if finite(res_v) and lo <= res_v <= hi:
        od.rectangle((x0, max(py0, py(res_v) - 14), x1, min(py1, py(res_v) + 14)), fill=hex_rgba(DOWN_COL, 44))
    if finite(sup_v) and lo <= sup_v <= hi:
        od.rectangle((x0, max(py0, py(sup_v) - 14), x1, min(py1, py(sup_v) + 14)), fill=hex_rgba(UP_COL, 44))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    for j in range(5):
        gy = py0 + j * (py1 - py0) / 4
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
    if finite(res_v) and lo <= res_v <= hi:
        dashed_line(c.d, x0, py(res_v), x1, DOWN_COL, dash=12, gap=6, width=2)
    if finite(sup_v) and lo <= sup_v <= hi:
        dashed_line(c.d, x0, py(sup_v), x1, UP_COL, dash=12, gap=6, width=2)
    pts20 = [(x0 + (i + 0.5) * step, py(v)) for i, v in enumerate(e20)]
    if len(pts20) > 1:
        c.d.line(pts20, fill=SEC_COL, width=3)

    bh_w = max(8, int(step * 0.35))
    for i, b in enumerate(visible):
        cx = x0 + (i + 0.5) * step
        col = UP_COL if b.close >= b.open else DOWN_COL
        c.d.line((cx, py(b.high), cx, py(b.low)), fill=col, width=3)
        top, bot = min(py(b.open), py(b.close)), max(py(b.open), py(b.close))
        c.d.rounded_rectangle((cx - bh_w, top, cx + bh_w, max(top + 4, bot)), radius=3, fill=col)

    dashed_line(c.d, x0, py(visible[-1].close), x1, ACCENT_COL, dash=6, gap=5, width=2)
    for k in range(4):
        idx = min(len(visible) - 1, int(k * (len(visible) - 1) / 3))
        tx = x0 + (idx + 0.5) * step
        ts = datetime.fromtimestamp(visible[idx].end, timezone.utc).strftime('%H:%M') + (' UTC' if k == 3 else '')
        c.text(int(max(x0, min(x1 - 95, tx - 32))), 702, ts, 17, MUTED_COL, 'mono')

    c.card((950, 108, 1396, 744), fill=PANEL_COL, outline=LINE_COL)
    c.text(978, 130, 'KEY PRICE LEVELS', 20, ACCENT_COL, 'bold')

    ladder = []
    if finite(res24) and (not finite(res_v) or abs(res24 - res_v) / max(price, 1e-6) > 0.002):
        ladder.append(('TODAY HIGH', res24, DOWN_COL))
    if finite(res_v):
        ladder.append(('CEILING (RES)', res_v, DOWN_COL))
    ladder.append(('PRICE NOW', price, ACCENT_COL))
    if finite(vwap_val):
        ladder.append(('AVERAGE PRICE', vwap_val, SEC_COL))
    if finite(sup_v):
        ladder.append(('FLOOR (SUP)', sup_v, UP_COL))
    if finite(sup24) and (not finite(sup_v) or abs(sup24 - sup_v) / max(price, 1e-6) > 0.002):
        ladder.append(('TODAY LOW', sup24, UP_COL))
    ladder.sort(key=lambda r: r[1], reverse=True)
    ladder = ladder[:5]

    row_h, start_y = 98, 180
    for idx, (lbl, val, col) in enumerate(ladder):
        ry = start_y + idx * (row_h + 12)
        is_now = lbl == 'PRICE NOW'
        c.d.rounded_rectangle((974, ry, 1372, ry + row_h), radius=14,
                              fill='#1B263B' if is_now else CARD_BG, outline=col if is_now else LINE_COL, width=2)
        c.d.rounded_rectangle((974, ry, 984, ry + row_h), radius=4, fill=col)
        c.text(1000, ry + 14, lbl, 16, col if is_now else MUTED_COL, 'bold')
        c.text(1000, ry + 42, fmt_price(val), 30, INK_COL if is_now else col, 'mono')
        if not is_now and price > 0:
            dstr = f'{(val - price) / price * 100.0:+.1f}%'
            dw = int(c.d.textlength(dstr, font=load_font(19, 'mono')))
            c.text(1354 - dw, ry + 48, dstr, 19, col, 'mono')
        else:
            c.text(1292, ry + 48, 'LIVE', 18, ACCENT_COL, 'bold')

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), vwap_val, price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} levels to watch', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 4: MARKET MOOD SCORECARD (GLOWING CURVE + 4 SIMPLE METERS)
# =====================================================================
def _render_momentum_pulse(snapshot, m, a, visible, ema20, ema50, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'MARKET MOOD', mood_col, price, chg_24h, mood_col)

    c.card((44, 108, 1396, 540), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1 = 76, 1210, 152, 480
    closes = [b.close for b in visible]
    lo, hi = min(closes), max(closes)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    lo -= span * 0.14
    hi += span * 0.14
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    pts = [(x0 + i * (x1 - x0) / max(1, len(closes) - 1), py(v)) for i, v in enumerate(closes)]

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon([(pts[0][0], py1)] + pts + [(pts[-1][0], py1)], fill=hex_rgba(mood_col, 48))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    grid_ticks = []
    for j in range(4):
        gy = py0 + j * (py1 - py0) / 3
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, fmt_price(hi - j * (hi - lo) / 3)))

    vwap_val = a.get('vwap')
    level_tags = []
    if finite(vwap_val) and lo <= vwap_val <= hi:
        dashed_line(c.d, x0, py(vwap_val), x1, SEC_COL, dash=10, gap=6, width=2)
        level_tags.append((py(vwap_val), 'AVG ' + fmt_price(vwap_val), SEC_COL, '#071018'))

    if len(pts) > 1:
        c.d.line(pts, fill=mood_col, width=5)
    ex, ey = pts[-1]
    c.d.ellipse((ex - 8, ey - 8, ex + 8, ey + 8), fill=mood_col, outline=INK_COL, width=3)
    level_tags.append((ey, fmt_price(price), mood_col, '#071018'))
    _place_axis_tags(c, x1, py0, py1, grid_ticks, level_tags)

    for k in range(5):
        idx = min(len(visible) - 1, int(k * (len(visible) - 1) / 4))
        tx = x0 + idx * (x1 - x0) / max(1, len(visible) - 1)
        ts = datetime.fromtimestamp(visible[idx].end, timezone.utc).strftime('%H:%M') + (' UTC' if k == 4 else '')
        c.text(int(max(x0, min(x1 - 95, tx - 32))), 496, ts, 17, MUTED_COL, 'mono')

    rv, rsi_val = m.get('relative_volume'), m.get('rsi')
    trend_ok = visible[-1].close > ema20[-1] > ema50[-1]
    bear_ok = visible[-1].close < ema20[-1] < ema50[-1]
    trend_lbl = 'UPTREND' if trend_ok else 'DOWNTREND' if bear_ok else 'SIDEWAYS'
    trend_col = UP_COL if trend_ok else DOWN_COL if bear_ok else ACCENT_COL

    cards = (
        ('24H MOVE', fmt_pct(chg_24h), mood_col, max(0.08, min(1.0, abs(chg_24h or 0) / 15.0)), 'Big mover' if abs(chg_24h or 0) >= 5 else 'Steady pace'),
        ('TRADING VOLUME', f'{rv:.1f}x' if finite(rv) else 'N/A', ACCENT_COL if finite(rv) and rv >= 2 else SEC_COL, max(0.08, min(1.0, (rv or 0) / 3.5)), 'Heavy action' if finite(rv) and rv >= 2 else 'Normal flow'),
        ('HEAT (RSI)', f'{rsi_val:.0f}' if finite(rsi_val) else 'N/A', DOWN_COL if finite(rsi_val) and rsi_val >= 70 else UP_COL if finite(rsi_val) and rsi_val <= 30 else SEC_COL, max(0.05, min(1.0, (rsi_val or 50) / 100.0)), 'Overheated' if finite(rsi_val) and rsi_val >= 70 else 'Cooled off' if finite(rsi_val) and rsi_val <= 30 else 'Balanced'),
        ('TREND DIRECTION', trend_lbl, trend_col, 0.85 if trend_ok or bear_ok else 0.50, 'Price above avg' if trend_ok else 'Price below avg' if bear_ok else 'Mixed signals'),
    )
    cw, cy, ch = 322, 566, 260
    for i, (title, val, col, fill_f, sub) in enumerate(cards):
        kx = 44 + i * (cw + 24)
        c.card((kx, cy, kx + cw, cy + ch), fill=PANEL_COL, outline=col if i == 0 else LINE_COL)
        c.text(kx + 22, cy + 22, title, 16, MUTED_COL, 'bold')
        c.text(kx + 22, cy + 68, val, 42, col, 'mono')
        c.text(kx + 22, cy + 134, sub, 20, INK_COL)
        bx0, by0, bx1 = kx + 22, cy + 196, kx + cw - 22
        c.d.rounded_rectangle((bx0, by0, bx1, by0 + 18), radius=9, fill='#1E293B')
        c.d.rounded_rectangle((bx0, by0, int(bx0 + max(18, (bx1 - bx0) * fill_f)), by0 + 18), radius=9, fill=col)

    c.text(46, 854, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · quick market mood', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 5: SHORT vs DAILY MOVE (MULTI-TIMEFRAME BARS)
# =====================================================================
def _render_timeframe_bars(snapshot, m, a, cs, visible, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'SHORT vs DAILY MOVE', SEC_COL, price, chg_24h, mood_col)

    # Compute exact multi-timeframe % returns from saved 15m candles
    def ret(bars):
        if len(cs) > bars and cs[-(bars + 1)].close > 0:
            return (cs[-1].close - cs[-(bars + 1)].close) / cs[-(bars + 1)].close * 100.0
        return None

    tf_rows = [
        ('Last 15 Min', ret(1)),
        ('Last 1 Hour', ret(4)),
        ('Last 4 Hours', ret(16)),
        ('Last 12 Hours', ret(48)),
        ('Last 24 Hours', chg_24h if finite(chg_24h) else ret(96)),
    ]
    tf_rows = [(lbl, v) for lbl, v in tf_rows if finite(v)]

    # Left 56%: Big Horizontal Momentum Bars
    c.card((44, 108, 848, 744), fill=CARD_BG, outline=LINE_COL)
    c.text(74, 132, 'HOW FAST IS IT MOVING?', 22, ACCENT_COL, 'bold')
    c.text(74, 166, 'Green = price up  ·  Red = price down across each time window', 17, MUTED_COL)

    max_abs = max((abs(v) for _, v in tf_rows), default=1.0) or 1.0
    zero_x = 460
    max_bar = 250
    c.d.line((zero_x, 220, zero_x, 700), fill=LINE_COL, width=2)

    row_gap = 92
    for i, (lbl, val) in enumerate(tf_rows):
        ry = 236 + i * row_gap
        col = UP_COL if val >= 0 else DOWN_COL
        c.text(74, ry + 12, lbl, 22, INK_COL, 'bold')
        bar_len = max(12, int(abs(val) / max_abs * max_bar))
        if val >= 0:
            c.d.rounded_rectangle((zero_x, ry + 4, zero_x + bar_len, ry + 48), radius=8, fill=col)
            c.text(zero_x + bar_len + 14, ry + 12, f'{val:+.2f}%', 22, col, 'mono')
        else:
            c.d.rounded_rectangle((zero_x - bar_len, ry + 4, zero_x, ry + 48), radius=8, fill=col)
            vstr = f'{val:+.2f}%'
            vw = int(c.d.textlength(vstr, font=load_font(22, 'mono')))
            c.text(max(225, zero_x - bar_len - 14 - vw), ry + 12, vstr, 22, col, 'mono')

    # Right 40%: Clean 12h Price Sparkline + Takeaway Box
    c.card((872, 108, 1396, 744), fill=PANEL_COL, outline=LINE_COL)
    c.text(900, 132, '12-HOUR PRICE PATH', 20, SEC_COL, 'bold')
    x0, x1, py0, py1 = 900, 1364, 190, 500
    closes = [b.close for b in visible]
    lo, hi = min(closes), max(closes)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    py = lambda v: py1 - (v - lo) / span * (py1 - py0)
    pts = [(x0 + i * (x1 - x0) / max(1, len(closes) - 1), py(v)) for i, v in enumerate(closes)]

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon([(pts[0][0], py1)] + pts + [(pts[-1][0], py1)], fill=hex_rgba(mood_col, 42))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)
    if len(pts) > 1:
        c.d.line(pts, fill=mood_col, width=4)
    ex, ey = pts[-1]
    c.d.ellipse((ex - 7, ey - 7, ex + 7, ey + 7), fill=mood_col, outline=INK_COL, width=2)

    # Simple plain-English summary card inside right panel
    all_green = all(v > 0 for _, v in tf_rows)
    all_red = all(v < 0 for _, v in tf_rows)
    summary_title = 'ALL TIMEFRAMES GREEN' if all_green else 'ALL TIMEFRAMES RED' if all_red else 'MIXED TIMEFRAMES'
    summary_col = UP_COL if all_green else DOWN_COL if all_red else ACCENT_COL
    summary_desc = (
        'Short-term and daily moves are aligned upward.' if all_green else
        'Short-term and daily moves are aligned downward.' if all_red else
        'Short-term action is pulling against the daily move.'
    )
    c.card((900, 536, 1368, 712), fill=CARD_BG, outline=summary_col)
    c.text(924, 560, summary_title, 22, summary_col, 'bold')
    c.wrap(924, 604, summary_desc, 420, 21, 3, INK_COL)

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · multi-timeframe check', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 6: WHERE MOST TRADING HAPPENED (HEAVIEST VOLUME ZONES)
# =====================================================================
def _render_volume_zones(snapshot, m, a, visible, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'BUSIEST PRICE ZONES', ACCENT_COL, price, chg_24h, mood_col)

    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, vx0, vx1, py0, py1 = 74, 880, 910, 1218, 168, 690
    c.text(74, 126, 'PRICE CANDLES (LAST 48 BARS)', 18, MUTED_COL, 'bold')
    c.text(910, 126, 'MOST TRADED PRICE LEVELS', 18, ACCENT_COL, 'bold')

    lo = min(b.low for b in visible)
    hi = max(b.high for b in visible)
    span = hi - lo or max(abs(hi) * 0.001, 1e-6)
    lo -= span * 0.06
    hi += span * 0.06
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    step = (x1 - x0) / len(visible)

    # Distribute visible volume into 16 horizontal price buckets
    bins = 16
    bin_vol = [0.0] * bins
    bstep = (hi - lo) / bins
    for b in visible:
        mid = (b.high + b.low + b.close) / 3.0
        idx = max(0, min(bins - 1, int((mid - lo) / bstep)))
        bin_vol[idx] += b.volume
    poc_i = max(range(bins), key=lambda i: bin_vol[i])
    poc_price = lo + (poc_i + 0.5) * bstep
    max_bv = max(bin_vol) or 1.0

    # Shaded gold band across the busiest zone
    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    poc_y = py(poc_price)
    od.rectangle((x0, max(py0, poc_y - 16), vx1, min(py1, poc_y + 16)), fill=hex_rgba(ACCENT_COL, 38))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    grid_ticks = []
    for j in range(5):
        gy = py0 + j * (py1 - py0) / 4
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, fmt_price(hi - j * (hi - lo) / 4)))

    dashed_line(c.d, x0, poc_y, vx1, ACCENT_COL, dash=10, gap=6, width=2)

    bh_w = max(5, int(step * 0.36))
    for i, b in enumerate(visible):
        cx = x0 + (i + 0.5) * step
        col = UP_COL if b.close >= b.open else DOWN_COL
        c.d.line((cx, py(b.high), cx, py(b.low)), fill=col, width=2)
        top, bot = min(py(b.open), py(b.close)), max(py(b.open), py(b.close))
        c.d.rounded_rectangle((cx - bh_w, top, cx + bh_w, max(top + 3, bot)), radius=2, fill=col)

    # Horizontal volume-at-price bars on right
    c.d.line((vx0 - 12, py0, vx0 - 12, py1), fill=LINE_COL, width=2)
    bar_h = (py1 - py0) / bins
    for i, bv in enumerate(bin_vol):
        by_top = py1 - (i + 1) * bar_h + 3
        by_bot = py1 - i * bar_h - 3
        bw = max(6, int((bv / max_bv) * (vx1 - vx0 - 10)))
        col = ACCENT_COL if i == poc_i else SEC_COL
        c.d.rounded_rectangle((vx0, by_top, vx0 + bw, by_bot), radius=5, fill=col)

    level_tags = [
        (poc_y, 'TOP ' + fmt_price(poc_price), ACCENT_COL, '#071018'),
        (py(price), fmt_price(price), mood_col, '#071018'),
    ]
    _place_axis_tags(c, vx1, py0, py1, grid_ticks, level_tags)
    c.text(74, 704, f'Gold bar = Busiest trading price zone ({fmt_price(poc_price)}) where the most volume clustered', 17, MUTED_COL)

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · volume distribution by price', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 7: WHERE IS PRICE TODAY? (24H RANGE SLIDER + SPARKLINE)
# =====================================================================
def _render_range_meter(snapshot, m, a, cs, visible, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, '24H RANGE CHECK', SEC_COL, price, chg_24h, mood_col)

    day_bars = cs[-96:] if len(cs) >= 96 else visible
    day_lo = min(b.low for b in day_bars)
    day_hi = max(b.high for b in day_bars)
    day_span = day_hi - day_lo or max(abs(price) * 0.001, 1e-6)
    pos_pct = max(0.0, min(100.0, (price - day_lo) / day_span * 100.0))
    zone_txt = 'NEAR TODAY HIGH' if pos_pct >= 75 else 'NEAR TODAY LOW' if pos_pct <= 25 else 'MID-RANGE TODAY'
    zone_col = UP_COL if pos_pct >= 75 else DOWN_COL if pos_pct <= 25 else ACCENT_COL

    # Top Big 24h Range Slider Card
    c.card((44, 108, 1396, 360), fill=PANEL_COL, outline=zone_col)
    c.text(76, 132, 'WHERE IS PRICE INSIDE TODAY\'S 24H RANGE?', 22, INK_COL, 'bold')
    z_w = int(c.d.textlength(zone_txt, font=load_font(20, 'bold'))) + 32
    c.d.rounded_rectangle((1364 - z_w, 128, 1364, 166), radius=10, fill=CARD_BG, outline=zone_col, width=2)
    c.text(1364 - z_w + 16, 136, zone_txt, 20, zone_col, 'bold')

    # Giant slider track
    tx0, tx1, ty = 76, 1364, 232
    c.d.rounded_rectangle((tx0, ty, tx1, ty + 28), radius=14, fill='#1E293B')
    fill_x = int(tx0 + (tx1 - tx0) * (pos_pct / 100.0))
    c.d.rounded_rectangle((tx0, ty, max(tx0 + 28, fill_x), ty + 28), radius=14, fill=zone_col)
    # Glowing marker pin
    c.d.ellipse((fill_x - 16, ty - 2, fill_x + 16, ty + 30), fill=INK_COL, outline=zone_col, width=4)
    pin_lbl = f'{pos_pct:.0f}% OF RANGE  ({fmt_price(price)})'
    plw = int(c.d.textlength(pin_lbl, font=load_font(20, 'mono')))
    c.text(int(max(tx0, min(tx1 - plw, fill_x - plw / 2))), ty - 38, pin_lbl, 20, INK_COL, 'mono')

    c.text(tx0, ty + 46, '24H LOW  ' + fmt_price(day_lo), 22, DOWN_COL, 'mono')
    hi_lbl = '24H HIGH  ' + fmt_price(day_hi)
    c.text(tx1 - int(c.d.textlength(hi_lbl, font=load_font(22, 'mono'))), ty + 46, hi_lbl, 22, UP_COL, 'mono')
    mid_lbl = f'24h Spread: {(day_hi - day_lo) / max(day_lo, 1e-6) * 100.0:.2f}%'
    c.text(int((tx0 + tx1) / 2 - c.d.textlength(mid_lbl, font=load_font(20, 'mono')) / 2), ty + 48, mid_lbl, 20, MUTED_COL, 'mono')

    # Bottom Card: Clean 24h Price Curve with High/Low Bands
    c.card((44, 384, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1 = 76, 1210, 428, 690
    closes = [b.close for b in day_bars]
    lo, hi = day_lo - day_span * 0.08, day_hi + day_span * 0.08
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    pts = [(x0 + i * (x1 - x0) / max(1, len(closes) - 1), py(v)) for i, v in enumerate(closes)]

    overlay = Image.new('RGBA', c.image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon([(pts[0][0], py1)] + pts + [(pts[-1][0], py1)], fill=hex_rgba(mood_col, 38))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    dashed_line(c.d, x0, py(day_hi), x1, UP_COL, dash=10, gap=6, width=2)
    dashed_line(c.d, x0, py(day_lo), x1, DOWN_COL, dash=10, gap=6, width=2)
    if len(pts) > 1:
        c.d.line(pts, fill=mood_col, width=4)
    ex, ey = pts[-1]
    c.d.ellipse((ex - 7, ey - 7, ex + 7, ey + 7), fill=mood_col, outline=INK_COL, width=2)

    level_tags = [
        (py(day_hi), 'HI ' + fmt_price(day_hi), UP_COL, '#071018'),
        (ey, fmt_price(price), ACCENT_COL, '#071018'),
        (py(day_lo), 'LO ' + fmt_price(day_lo), DOWN_COL, INK_COL),
    ]
    _place_axis_tags(c, x1, py0, py1, [], level_tags)
    c.text(76, 706, '24-hour closed-candle path between today\'s lowest and highest levels', 17, MUTED_COL)

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · 24h range check', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 8: BUYERS vs SELLERS (LAST 8 BIG CANDLES SPOTLIGHT)
# =====================================================================
def _render_candle_battle(snapshot, m, a, cs, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    recent = cs[-8:]
    greens = sum(1 for b in recent if b.close >= b.open)
    reds = len(recent) - greens
    tag = f'BUYERS {greens}  vs  SELLERS {reds}'
    tcol = UP_COL if greens > reds else DOWN_COL if reds > greens else ACCENT_COL
    _draw_header(c, snapshot, tf_label, tag, tcol, price, chg_24h, mood_col)

    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    c.text(74, 130, f'LAST {len(recent)} CLOSED CANDLES  ·  CLOSE-UP BATTLE', 20, INK_COL, 'bold')
    c.text(74, 162, 'Each candle shows % move and volume — gold volume bar = biggest trading burst', 17, MUTED_COL)

    x0, x1, py0, py1, vy0, vy1 = 84, 1216, 224, 540, 578, 680
    lo = min(b.low for b in recent)
    hi = max(b.high for b in recent)
    span = hi - lo or max(abs(price) * 0.001, 1e-6)
    lo -= span * 0.14
    hi += span * 0.14
    py = lambda v: py1 - (v - lo) / (hi - lo) * (py1 - py0)
    step = (x1 - x0) / len(recent)

    grid_ticks = []
    for j in range(4):
        gy = py0 + j * (py1 - py0) / 3
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, fmt_price(hi - j * (hi - lo) / 3)))

    vols = [b.volume for b in recent]
    max_v = max(vols, default=1) or 1
    peak_i = max(range(len(recent)), key=lambda i: recent[i].volume)
    c.d.line((x0, vy0 - 12, x1, vy0 - 12), fill=LINE_COL, width=1)

    for i, b in enumerate(recent):
        cx = x0 + (i + 0.5) * step
        col = UP_COL if b.close >= b.open else DOWN_COL
        c.d.line((cx, py(b.high), cx, py(b.low)), fill=col, width=4)
        top, bot = min(py(b.open), py(b.close)), max(py(b.open), py(b.close))
        c.d.rounded_rectangle((cx - 26, top, cx + 26, max(top + 6, bot)), radius=5, fill=col)
        # Candle % move label right above each candle
        bpct = (b.close - b.open) / max(b.open, 1e-6) * 100.0
        plbl = f'{bpct:+.2f}%'
        pw = int(c.d.textlength(plbl, font=load_font(16, 'mono')))
        c.text(int(cx - pw / 2), max(py0 - 24, py(b.high) - 26), plbl, 16, col, 'mono')
        # Volume bar
        vh = max(6, (b.volume / max_v) * (vy1 - vy0 - 12))
        vcol = ACCENT_COL if i == peak_i else col
        c.d.rounded_rectangle((cx - 24, vy1 - vh, cx + 24, vy1), radius=5, fill=vcol)
        ts = datetime.fromtimestamp(b.end, timezone.utc).strftime('%H:%M')
        tw = int(c.d.textlength(ts, font=load_font(16, 'mono')))
        c.text(int(cx - tw / 2), 694, ts, 16, ACCENT_COL if i == peak_i else MUTED_COL, 'mono')

    level_tags = [(py(price), fmt_price(price), ACCENT_COL, '#071018')]
    _place_axis_tags(c, x1, py0, py1, grid_ticks, level_tags)
    c.text(x1 + 14, vy0 + 36, 'Gold = Peak', 15, ACCENT_COL, 'mono')

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · last 8 candles close-up', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 9: IF / THEN DECISION FLOWCHART DIAGRAM (BREAKOUT vs FLOOR)
# =====================================================================
def _render_decision_flowchart(snapshot, m, a, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'DECISION MAP', ACCENT_COL, price, chg_24h, mood_col)

    res_v, sup_v = m.get('resistance'), m.get('support')
    rv, rsi_val = m.get('relative_volume'), m.get('rsi')
    res_txt = fmt_price(res_v) if finite(res_v) else 'Recent High'
    sup_txt = fmt_price(sup_v) if finite(sup_v) else 'Recent Low'
    d_res = f'{(res_v - price) / price * 100.0:+.1f}%' if finite(res_v) and price > 0 else ''
    d_sup = f'{(sup_v - price) / price * 100.0:+.1f}%' if finite(sup_v) and price > 0 else ''

    # Main diagram card
    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    c.text(76, 130, f'HOW TO READ ${snapshot.symbol} FROM HERE  ·  TWO KEY SCENARIOS', 20, MUTED_COL, 'bold')

    # Left Node: Current Price Hub
    c.card((82, 330, 444, 520), fill='#162033', outline=ACCENT_COL)
    c.d.rounded_rectangle((82, 330, 94, 520), radius=4, fill=ACCENT_COL)
    c.text(114, 352, 'STARTING POINT', 16, ACCENT_COL, 'bold')
    c.text(114, 386, f'${snapshot.symbol} NOW', 24, MUTED_COL, 'bold')
    c.text(114, 424, fmt_price(price), 44, INK_COL, 'mono')
    c.text(114, 480, f'24h: {fmt_pct(chg_24h)}  ·  Vol: {rv:.1f}x' if finite(rv) else f'24h: {fmt_pct(chg_24h)}', 17, mood_col, 'mono')

    # Branching connector lines + arrowheads (UP to Bullish box, DOWN to Bearish box)
    # Upward elbow connector
    c.d.line((444, 392, 535, 392, 535, 286, 616, 286), fill=UP_COL, width=4)
    c.d.polygon([(628, 286), (608, 275), (608, 297)], fill=UP_COL)
    # Downward elbow connector
    c.d.line((444, 458, 535, 458, 535, 566, 616, 566), fill=DOWN_COL, width=4)
    c.d.polygon([(628, 566), (608, 555), (608, 577)], fill=DOWN_COL)

    # Top Branch: Bullish Scenario Card
    c.card((632, 186, 1356, 396), fill=PANEL_COL, outline=UP_COL)
    c.d.rounded_rectangle((658, 208, 868, 244), radius=8, fill=UP_COL)
    c.text(674, 215, 'BULLISH SCENARIO', 18, '#071018', 'bold')
    if d_res:
        c.text(892, 215, f'Ceiling {d_res} away', 19, UP_COL, 'mono')
    c.text(658, 260, f'IF price closes cleanly above {res_txt}', 28, INK_COL, 'bold')
    c.wrap(658, 308, 'Watch for strong volume follow-through and a clean retest holding above the ceiling.', 668, 21, 2, MUTED_COL)

    # Bottom Branch: Bearish Scenario Card
    c.card((632, 466, 1356, 676), fill=PANEL_COL, outline=DOWN_COL)
    c.d.rounded_rectangle((658, 488, 874, 524), radius=8, fill=DOWN_COL)
    c.text(674, 495, 'BEARISH SCENARIO', 18, INK_COL, 'bold')
    if d_sup:
        c.text(898, 495, f'Floor {d_sup} away', 19, DOWN_COL, 'mono')
    c.text(658, 540, f'IF price breaks below {sup_txt}', 28, INK_COL, 'bold')
    c.wrap(658, 588, 'Watch for sellers stepping in on rising volume and whether buyers defend the next lower level.', 668, 21, 2, MUTED_COL)

    # Center VS badge between branches
    c.d.rounded_rectangle((492, 405, 578, 445), radius=10, fill='#0B121E', outline=LINE_COL, width=2)
    c.text(516, 414, 'OR', 20, ACCENT_COL, 'bold')

    _draw_bottom_stats(c, rsi_val, rv, a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · visual scenario map', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 10: 3-STEP LIVE TRADER CHECKLIST DIAGRAM
# =====================================================================
def _render_checklist_diagram(snapshot, m, a, visible, ema20, ema50, tf_label, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, '3-STEP CHECKLIST', SEC_COL, price, chg_24h, mood_col)

    rv, rsi_val = m.get('relative_volume'), m.get('rsi')
    res_v, sup_v = m.get('resistance'), m.get('support')
    trend_up = visible[-1].close > ema20[-1] > ema50[-1]
    trend_dn = visible[-1].close < ema20[-1] < ema50[-1]

    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    c.text(76, 130, f'BEFORE TRADING ${snapshot.symbol}  ·  3 LIVE CHECKS AT A GLANCE', 21, ACCENT_COL, 'bold')

    steps = [
        (
            '01', 'CHECK THE TREND',
            'UPTREND' if trend_up else 'DOWNTREND' if trend_dn else 'SIDEWAYS',
            UP_COL if trend_up else DOWN_COL if trend_dn else ACCENT_COL,
            f'Price ({fmt_price(price)}) is ' + ('above both fast & slow averages.' if trend_up else 'below both averages.' if trend_dn else 'choppy between averages — patience pays.'),
        ),
        (
            '02', 'CHECK TRADING VOLUME',
            f'{rv:.1f}x SPIKE' if finite(rv) and rv >= 2.0 else f'{rv:.1f}x NORMAL' if finite(rv) else 'CHECKING',
            ACCENT_COL if finite(rv) and rv >= 2.0 else SEC_COL,
            'Heavy participation confirms real interest behind this move.' if finite(rv) and rv >= 2.0 else 'Moderate volume — watch for a volume burst before chasing.',
        ),
        (
            '03', 'CHECK CEILING & FLOOR',
            f'{fmt_price(sup_v)} — {fmt_price(res_v)}',
            UP_COL if (chg_24h or 0) >= 0 else DOWN_COL,
            f'Nearest floor sits at {fmt_price(sup_v)} and ceiling sits at {fmt_price(res_v)}. Always know your exit level first.',
        ),
    ]

    for i, (num, title, status, col, desc) in enumerate(steps):
        ry = 186 + i * 176
        c.card((76, ry, 1364, ry + 150), fill=PANEL_COL, outline=col if i == 0 else LINE_COL)
        # Step number circle/badge
        c.d.rounded_rectangle((104, ry + 34, 186, ry + 116), radius=16, fill=col)
        c.text(122, ry + 54, num, 34, '#071018', 'bold')
        # Title & description
        c.text(216, ry + 26, title, 26, INK_COL, 'bold')
        c.wrap(216, ry + 68, desc, 740, 21, 2, MUTED_COL)
        # Right status pill
        sw = int(c.d.textlength(status, font=load_font(22, 'mono'))) + 36
        c.d.rounded_rectangle((1334 - sw, ry + 48, 1334, ry + 100), radius=12, fill=CARD_BG, outline=col, width=2)
        c.text(1334 - sw + 18, ry + 61, status, 22, col, 'mono')
        # Vertical connector arrow to next step
        if i < 2:
            c.d.line((145, ry + 150, 145, ry + 176), fill=LINE_COL, width=3)

    _draw_bottom_stats(c, rsi_val, rv, a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · 3-step live checklist', 18, MUTED_COL)
    return c.image


def render(snapshot, m, directory, *, context):
    if context.get('renderer') != VERSION or context.get('font_pack') != FONT_PACK:
        raise ValueError('Versioned chart resources unavailable')
    engine = context.get('engine')
    if type(engine) is not int or type(context.get('palette', 1)) is not int:
        raise ValueError('Invalid chart context')
    if not eligible(engine, m, context):
        raise ValueError('Engine evidence unavailable')

    a = calculate(snapshot, m, context)
    cs = snapshot.candles
    cl = [b.close for b in cs]
    visible = cs[-48:]
    tf_label = f'{snapshot.interval // 60}m'
    price = float(m['price'])

    changes = context.get('changes') or {}
    chg_24h = changes.get('24h')
    if not finite(chg_24h) and len(cs) >= 97 and cs[-97].close > 0:
        chg_24h = (cs[-1].close - cs[-97].close) / cs[-97].close * 100.0
    elif not finite(chg_24h) and len(visible) >= 2 and visible[0].open > 0:
        chg_24h = (visible[-1].close - visible[0].open) / visible[0].open * 100.0
    mood_col = UP_COL if (chg_24h or 0) >= 0 else DOWN_COL

    ema20 = ema(cl, 20)[-len(visible):]
    ema50 = ema(cl, 50)[-len(visible):]
    rv = m.get('relative_volume')
    res_v, sup_v = m.get('resistance'), m.get('support')

    if finite(rv) and rv >= 2.5:
        hero_tag, hero_col = f'VOLUME SPIKE  {rv:.1f}x', ACCENT_COL
    elif finite(res_v) and price >= res_v * 0.992:
        hero_tag, hero_col = 'AT CEILING (RES)', UP_COL
    elif finite(sup_v) and price <= sup_v * 1.008:
        hero_tag, hero_col = 'AT FLOOR (SUP)', DOWN_COL
    elif visible[-1].close > ema20[-1] > ema50[-1]:
        hero_tag, hero_col = 'UPTREND', UP_COL
    elif visible[-1].close < ema20[-1] < ema50[-1]:
        hero_tag, hero_col = 'DOWNTREND', DOWN_COL
    else:
        hero_tag, hero_col = 'SIDEWAYS RANGE', ACCENT_COL

    # Auto-rotate across all 10 layman-friendly Pro Chart & Visual Diagram formats!
    if context.get('peer_curves') and len(context['peer_curves']) >= 2:
        img = _render_versus_battle(snapshot, context, tf_label)
    elif engine in (19, 21):
        img = _render_decision_flowchart(snapshot, m, a, tf_label, price, chg_24h, mood_col)
    elif engine in (16, 17, 22):
        img = _render_checklist_diagram(snapshot, m, a, visible, ema20, ema50, tf_label, price, chg_24h, mood_col)
    elif engine in (6, 10, 20):
        img = _render_levels_radar(snapshot, m, a, cs, ema20, tf_label, price, chg_24h, mood_col)
    elif engine in (7, 14):
        img = _render_timeframe_bars(snapshot, m, a, cs, visible, tf_label, price, chg_24h, mood_col)
    elif engine in (1, 5):
        img = _render_volume_zones(snapshot, m, a, visible, tf_label, price, chg_24h, mood_col)
    elif engine in (8, 23):
        img = _render_range_meter(snapshot, m, a, cs, visible, tf_label, price, chg_24h, mood_col)
    elif engine in (15, 24):
        img = _render_candle_battle(snapshot, m, a, cs, tf_label, price, chg_24h, mood_col)
    elif engine in (2, 4, 25):
        img = _render_momentum_pulse(snapshot, m, a, visible, ema20, ema50, tf_label, price, chg_24h, mood_col)
    else:
        img = _render_hero_candles(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)

    return save(img, directory, colors=256)
