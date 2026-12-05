"""4-Format Pro Binance Square Charts: 100% factual OHLCV, auto-rotating mobile designs."""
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
PURPLE_COL = '#A78BFA'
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
    c.card((44, by, 44 + bw, by + bh), fill=PANEL_COL, outline=LINE_COL)
    rsi_state = 'OVERBOUGHT' if finite(rsi_val) and rsi_val >= 70 else 'OVERSOLD' if finite(rsi_val) and rsi_val <= 30 else 'NEUTRAL'
    rsi_col = DOWN_COL if rsi_state == 'OVERBOUGHT' else UP_COL if rsi_state == 'OVERSOLD' else SEC_COL
    c.text(62, by + 12, 'RSI (14) MOMENTUM', 15, MUTED_COL, 'bold')
    c.text(62, by + 38, f'{rsi_val:.1f}' if finite(rsi_val) else 'N/A', 30, rsi_col, 'mono')
    c.text(170, by + 46, rsi_state, 16, rsi_col, 'bold')
    if finite(rsi_val):
        gx0, gy0, gx1 = 285, by + 46, 44 + bw - 20
        c.d.rounded_rectangle((gx0, gy0, gx1, gy0 + 12), radius=6, fill='#1E293B')
        dot_x = gx0 + max(0.0, min(1.0, float(rsi_val) / 100.0)) * (gx1 - gx0)
        c.d.rounded_rectangle((gx0, gy0, max(gx0 + 8, dot_x), gy0 + 12), radius=6, fill=rsi_col)
        c.d.ellipse((dot_x - 7, gy0 - 1, dot_x + 7, gy0 + 13), fill=INK_COL)
        c.text(gx0, by + 22, '30', 13, MUTED_COL, 'mono')
        c.text(gx1 - 18, by + 22, '70', 13, MUTED_COL, 'mono')

    x2 = 44 + bw + 23
    rv_col = ACCENT_COL if finite(rv) and rv >= 2.0 else INK_COL
    c.card((x2, by, x2 + bw, by + bh), fill=PANEL_COL, outline=ACCENT_COL if finite(rv) and rv >= 2.0 else LINE_COL)
    c.text(x2 + 18, by + 12, 'RELATIVE VOLUME', 15, MUTED_COL, 'bold')
    c.text(x2 + 18, by + 38, f'{rv:.2f}x' if finite(rv) else 'N/A', 30, rv_col, 'mono')
    rv_lbl = 'HIGH ACTIVITY' if finite(rv) and rv >= 2.0 else 'NORMAL FLOW'
    c.text(x2 + 175, by + 46, rv_lbl, 16, rv_col if rv_lbl == 'HIGH ACTIVITY' else MUTED_COL, 'bold')

    x3 = x2 + bw + 23
    vwap_col = UP_COL if finite(vwap_val) and price >= vwap_val else DOWN_COL if finite(vwap_val) else INK_COL
    c.card((x3, by, x3 + bw, by + bh), fill=PANEL_COL, outline=LINE_COL)
    c.text(x3 + 18, by + 12, 'ROLLING VWAP', 15, MUTED_COL, 'bold')
    c.text(x3 + 18, by + 38, fmt_price(vwap_val), 30, vwap_col, 'mono')
    if finite(vwap_val) and vwap_val > 0:
        vdiff = (price - vwap_val) / vwap_val * 100.0
        vtxt = f'{vdiff:+.2f}% vs VWAP'
        vw = int(c.d.textlength(vtxt, font=load_font(16, 'mono')))
        c.text(x3 + bw - 18 - vw, by + 46, vtxt, 16, vwap_col, 'mono')


# =====================================================================
# FORMAT 1: HERO CANDLESTICK + ZONES + EMA CLOUD + VOLUME
# =====================================================================
def _render_hero_candles(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)
    res_v, sup_v = m.get('resistance'), m.get('support')

    c.card((44, 108, 1396, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1, vy0, vy1 = 74, 1206, 166, 560, 590, 692

    lx = 74
    for label, col in (('EMA 20', SEC_COL), ('EMA 50', ACCENT_COL), ('Resistance', DOWN_COL), ('Support', UP_COL)):
        c.d.rounded_rectangle((lx, 130, lx + 18, 140), radius=3, fill=col)
        c.text(lx + 26, 124, label, 18, MUTED_COL, 'bold')
        lx += int(c.d.textlength(label, font=load_font(18, 'bold'))) + 50

    dist_parts = []
    if finite(res_v) and price > 0:
        dist_parts.append(f'To Res {(res_v - price) / price * 100.0:+.1f}%')
    if finite(sup_v) and price > 0:
        dist_parts.append(f'To Sup {(sup_v - price) / price * 100.0:+.1f}%')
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
        ry = py(res_v)
        od.rectangle((x0, max(py0, ry - 13), x1, min(py1, ry + 13)), fill=hex_rgba(DOWN_COL, 42))
    if finite(sup_v) and lo <= sup_v <= hi:
        sy = py(sup_v)
        od.rectangle((x0, max(py0, sy - 13), x1, min(py1, sy + 13)), fill=hex_rgba(UP_COL, 42))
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
    c.text(x0, vy0 - 8, 'VOLUME', 15, MUTED_COL, 'bold')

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
        c.text(int(max(x0, min(x1 - c.d.textlength(ts, font=load_font(17, 'mono')), tx - c.d.textlength(ts, font=load_font(17, 'mono')) / 2))), 706, ts, 17, MUTED_COL, 'mono')

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), a.get('vwap'), price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} closed candles · 48 bars', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 2: VERSUS / LEADERBOARD BATTLE CARD (MULTI-COIN)
# =====================================================================
def _render_versus_battle(snapshot, context, tf_label):
    curves = context['peer_curves'][:3]
    ranked = sorted(curves, key=lambda p: p['indexed'][-1] - 100.0, reverse=True)
    leader_chg = ranked[0]['indexed'][-1] - 100.0
    mood_col = UP_COL if leader_chg >= 0 else DOWN_COL
    c = _init_canvas(mood_col)

    vs_title = '  vs  '.join('$' + p['symbol'] for p in ranked)
    c.text(46, 26, vs_title, 48, INK_COL, 'bold')
    badge = 'RELATIVE STRENGTH BATTLE'
    bw = int(c.d.textlength(badge, font=load_font(19, 'bold'))) + 36
    c.d.rounded_rectangle((1394 - bw, 34, 1394, 74), radius=12, fill='#162033', outline=ACCENT_COL, width=2)
    c.text(1394 - bw + 18, 43, badge, 19, ACCENT_COL, 'bold')

    palette_cols = (UP_COL, SEC_COL, ACCENT_COL)
    # Top 3 Leaderboard Cards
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
        c.text(kx + 92, 162, 'Leader on shared window' if i == 0 else f'{pct - leader_chg:+.2f}% vs #{1}', 16, MUTED_COL)

    # Full-width Normalized Performance Chart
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

    # Zero baseline
    zy = py(0.0)
    dashed_line(c.d, x0, zy, x1, MUTED_COL, dash=8, gap=6, width=2)

    # Soft glow under leader curve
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
    c.text(78, 784, 'Indexed to 0.0% at shared start close · exact same closed-candle timestamps', 17, MUTED_COL)
    c.text(46, 854, f'{snapshot.source} spot · {tf_label} peer comparison · closed observations', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 3: KEY-LEVELS RADAR HUD (ZOOMED ACTION + VERTICAL LADDER)
# =====================================================================
def _render_levels_radar(snapshot, m, a, cs, ema20, tf_label, hero_tag, hero_col, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'KEY LEVELS RADAR', ACCENT_COL, price, chg_24h, mood_col)

    visible = cs[-28:]
    e20 = ema20[-len(visible):]
    res_v, sup_v, vwap_val = m.get('resistance'), m.get('support'), a.get('vwap')
    res24, sup24 = m.get('resistance_24h'), m.get('support_24h')

    # Left 64%: Zoomed-in 28-candle chart
    c.card((44, 108, 926, 744), fill=CARD_BG, outline=LINE_COL)
    x0, x1, py0, py1 = 72, 888, 162, 686
    c.text(72, 124, f'ZOOMED PRICE ACTION  ·  LAST {len(visible)} BARS', 18, MUTED_COL, 'bold')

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

    ly = py(visible[-1].close)
    dashed_line(c.d, x0, ly, x1, ACCENT_COL, dash=6, gap=5, width=2)
    for k in range(4):
        idx = min(len(visible) - 1, int(k * (len(visible) - 1) / 3))
        tx = x0 + (idx + 0.5) * step
        ts = datetime.fromtimestamp(visible[idx].end, timezone.utc).strftime('%H:%M') + (' UTC' if k == 3 else '')
        c.text(int(max(x0, min(x1 - 95, tx - 32))), 702, ts, 17, MUTED_COL, 'mono')

    # Right 34%: Vertical Key-Levels Radar Ladder
    c.card((950, 108, 1396, 744), fill=PANEL_COL, outline=LINE_COL)
    c.text(978, 130, 'PRICE LEVEL LADDER', 20, ACCENT_COL, 'bold')

    ladder = []
    if finite(res24) and (not finite(res_v) or abs(res24 - res_v) / max(price, 1e-6) > 0.002):
        ladder.append(('24H HIGH', res24, DOWN_COL))
    if finite(res_v):
        ladder.append(('RESISTANCE', res_v, DOWN_COL))
    ladder.append(('CURRENT PRICE', price, ACCENT_COL))
    if finite(vwap_val):
        ladder.append(('ROLLING VWAP', vwap_val, SEC_COL))
    if finite(sup_v):
        ladder.append(('SUPPORT', sup_v, UP_COL))
    if finite(sup24) and (not finite(sup_v) or abs(sup24 - sup_v) / max(price, 1e-6) > 0.002):
        ladder.append(('24H LOW', sup24, UP_COL))
    ladder.sort(key=lambda r: r[1], reverse=True)
    ladder = ladder[:5]

    row_h = 98
    start_y = 180
    for idx, (lbl, val, col) in enumerate(ladder):
        ry = start_y + idx * (row_h + 12)
        is_now = lbl == 'CURRENT PRICE'
        c.d.rounded_rectangle((974, ry, 1372, ry + row_h), radius=14,
                              fill='#1B263B' if is_now else CARD_BG, outline=col if is_now else LINE_COL, width=2)
        c.d.rounded_rectangle((974, ry, 984, ry + row_h), radius=4, fill=col)
        c.text(1000, ry + 14, lbl, 16, col if is_now else MUTED_COL, 'bold')
        c.text(1000, ry + 42, fmt_price(val), 30, INK_COL if is_now else col, 'mono')
        if not is_now and price > 0:
            diff = (val - price) / price * 100.0
            dstr = f'{diff:+.2f}%'
            dw = int(c.d.textlength(dstr, font=load_font(19, 'mono')))
            c.text(1354 - dw, ry + 48, dstr, 19, col, 'mono')
        else:
            c.text(1292, ry + 48, 'LIVE', 18, ACCENT_COL, 'bold')

    _draw_bottom_stats(c, m.get('rsi'), m.get('relative_volume'), vwap_val, price)
    c.text(46, 860, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} key levels radar', 18, MUTED_COL)
    return c.image


# =====================================================================
# FORMAT 4: MOMENTUM PULSE INFOGRAPHIC (GLOWING AREA CURVE + 4 METERS)
# =====================================================================
def _render_momentum_pulse(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col):
    c = _init_canvas(mood_col)
    _draw_header(c, snapshot, tf_label, 'MOMENTUM PULSE', mood_col, price, chg_24h, mood_col)

    # Top glowing smooth price-area card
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
    # Multi-layer vertical fade under curve
    od.polygon([(pts[0][0], py1)] + pts + [(pts[-1][0], py1)], fill=hex_rgba(mood_col, 48))
    c.image = Image.alpha_composite(c.image.convert('RGBA'), overlay).convert('RGB')
    c.d = ImageDraw.Draw(c.image)

    grid_ticks = []
    for j in range(4):
        gy = py0 + j * (py1 - py0) / 3
        c.d.line((x0, gy, x1, gy), fill='#1A2538', width=1)
        grid_ticks.append((gy, fmt_price(hi - j * (hi - lo) / 3)))

    # VWAP line across area chart
    vwap_val = a.get('vwap')
    level_tags = []
    if finite(vwap_val) and lo <= vwap_val <= hi:
        dashed_line(c.d, x0, py(vwap_val), x1, SEC_COL, dash=10, gap=6, width=2)
        level_tags.append((py(vwap_val), 'VWAP ' + fmt_price(vwap_val), SEC_COL, '#071018'))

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

    # Bottom 4 Big Infographic Pulse Cards (2x2 or 4-across)
    rv = m.get('relative_volume')
    rsi_val = m.get('rsi')
    atr_pct = (m.get('atr') / price * 100.0) if finite(m.get('atr')) and price > 0 else None
    trend_ok = visible[-1].close > ema20[-1] > ema50[-1]
    bear_ok = visible[-1].close < ema20[-1] < ema50[-1]
    trend_lbl = 'BULLISH' if trend_ok else 'BEARISH' if bear_ok else 'MIXED'
    trend_col = UP_COL if trend_ok else DOWN_COL if bear_ok else ACCENT_COL

    cards = (
        ('24H MOMENTUM', fmt_pct(chg_24h), mood_col, max(0.08, min(1.0, abs(chg_24h or 0) / 15.0)), 'Strong move' if abs(chg_24h or 0) >= 5 else 'Steady tape'),
        ('VOLUME SPIKE', f'{rv:.2f}x' if finite(rv) else 'N/A', ACCENT_COL if finite(rv) and rv >= 2 else SEC_COL, max(0.08, min(1.0, (rv or 0) / 3.5)), 'Above avg' if finite(rv) and rv >= 1.5 else 'Normal flow'),
        ('RSI (14)', f'{rsi_val:.1f}' if finite(rsi_val) else 'N/A', DOWN_COL if finite(rsi_val) and rsi_val >= 70 else UP_COL if finite(rsi_val) and rsi_val <= 30 else SEC_COL, max(0.05, min(1.0, (rsi_val or 50) / 100.0)), 'Overbought' if finite(rsi_val) and rsi_val >= 70 else 'Oversold' if finite(rsi_val) and rsi_val <= 30 else 'Balanced'),
        ('TREND ALIGN', trend_lbl, trend_col, 0.85 if trend_ok or bear_ok else 0.50, f'ATR {atr_pct:.2f}%' if finite(atr_pct) else 'EMA 20/50'),
    )
    cw, cy, ch = 322, 566, 260
    for i, (title, val, col, fill_f, sub) in enumerate(cards):
        kx = 44 + i * (cw + 24)
        c.card((kx, cy, kx + cw, cy + ch), fill=PANEL_COL, outline=col if i == 0 else LINE_COL)
        c.text(kx + 22, cy + 22, title, 16, MUTED_COL, 'bold')
        c.text(kx + 22, cy + 68, val, 42, col, 'mono')
        c.text(kx + 22, cy + 134, sub, 20, INK_COL)
        # Visual meter bar at bottom of card
        bx0, by0, bx1 = kx + 22, cy + 196, kx + cw - 22
        c.d.rounded_rectangle((bx0, by0, bx1, by0 + 18), radius=9, fill='#1E293B')
        c.d.rounded_rectangle((bx0, by0, int(bx0 + max(18, (bx1 - bx0) * fill_f)), by0 + 18), radius=9, fill=col)

    c.text(46, 854, f'{snapshot.source} spot · {snapshot.symbol}/{snapshot.quote} · {tf_label} momentum pulse ({len(visible)} bars)', 18, MUTED_COL)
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
        hero_tag, hero_col = 'TESTING RESISTANCE', UP_COL
    elif finite(sup_v) and price <= sup_v * 1.008:
        hero_tag, hero_col = 'TESTING SUPPORT', DOWN_COL
    elif visible[-1].close > ema20[-1] > ema50[-1]:
        hero_tag, hero_col = 'BULLISH STRUCTURE', UP_COL
    elif visible[-1].close < ema20[-1] < ema50[-1]:
        hero_tag, hero_col = 'BEARISH STRUCTURE', DOWN_COL
    else:
        hero_tag, hero_col = 'RANGE STRUCTURE', ACCENT_COL

    # Smart 4-format auto-rotation based on engine & available peer data
    if context.get('peer_curves') and len(context['peer_curves']) >= 2:
        img = _render_versus_battle(snapshot, context, tf_label)
    elif engine in (1, 6, 10, 20, 21):
        img = _render_levels_radar(snapshot, m, a, cs, ema20, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)
    elif engine in (2, 4, 5, 7, 8, 14, 15, 16, 17, 19, 22, 23, 24, 25):
        img = _render_momentum_pulse(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)
    else:
        img = _render_hero_candles(snapshot, m, a, visible, ema20, ema50, tf_label, hero_tag, hero_col, price, chg_24h, mood_col)

    return save(img, directory, colors=256)
