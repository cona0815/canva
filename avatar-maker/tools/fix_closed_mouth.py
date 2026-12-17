#!/usr/bin/env python3
"""補上閉嘴的嘴巴 v1.0 2026-12-17
用法（在 avatar-maker 資料夾執行）：python tools/fix_closed_mouth.py
問題：有些表情的「閉嘴」「眨眼」圖層沒有畫嘴巴，說話 GIF 停頓時主播就沒有嘴巴。
做法：用「張嘴」圖層找出嘴巴的位置，在閉嘴、眨眼圖層補一條閉著的嘴，並放大圖層範圍、更新 parts.json。
  - 日式可愛（kawaii）、韓系貼圖（sticker）：從同一包裡畫得好的閉嘴表情借嘴巴，貼到正確位置（畫風一致）。
  - 日式漫畫（anime）：包裡沒有可借的閉嘴，用張嘴的輪廓顏色畫一條嘴線（微笑／平／生氣三種）。
已經有嘴巴的表情不會動，可以重複執行。
"""
import json, os
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

# 每個表情的閉嘴形狀：smile 微笑、flat 平、frown 生氣（嘴角往下）
SHAPE = {'酷酷': 'flat', '驚訝': 'flat', '思考中': 'flat', '生氣': 'frown'}
# 借嘴巴的來源表情（id）；沒列的畫風用畫的
DONOR = {'kawaii': {'smile': '1', 'flat': '3', 'frown': '3'},
         'sticker': {'smile': '1', 'flat': '3', 'frown': '6'}}


def load(p, o, s):
    return np.array(Image.open(f'packs/{p}/face_{o["id"]}_{s}.webp').convert('RGBA'))


def on_canvas(img, r, W, H):
    a = np.zeros((H, W, 4), np.uint8)
    a[r['y']:r['y'] + img.shape[0], r['x']:r['x'] + img.shape[1]] = img
    return a


def mouth_box(closed, opened):
    """張嘴有、閉嘴沒有的地方裡，最下面那一塊就是嘴巴。"""
    diff = (opened[..., 3] > 120) & (closed[..., 3] < 40)
    lab, n = ndimage.label(ndimage.binary_closing(diff, iterations=2))
    best = None
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        if len(ys) < 30:
            continue
        if best is None or ys.mean() > best[0]:
            best = (ys.mean(), xs.min(), ys.min(), xs.max(), ys.max())
    return best and best[1:]


def has_mouth(layer, box, pad=6):
    x0, y0, x1, y1 = box
    return (layer[y0 - pad:y1 + pad, x0 - pad:x1 + pad, 3] > 120).sum() > 40


def draw_line(W, H, box, shape, color, thick):
    """在 8 倍大的小畫布畫一條嘴線再縮小（反鋸齒）。"""
    x0, y0, x1, y1 = box
    mw = x1 - x0
    w = max(18, min(34, mw * 0.5))
    cx, cy = (x0 + x1) / 2, y0 + min(10, (y1 - y0) * 0.3)
    S = 8
    pad = 12
    bx0, by0 = int(cx - w / 2 - pad), int(cy - pad)
    bw, bh = int(w + pad * 2), int(pad * 2)
    big = Image.new('RGBA', (bw * S, bh * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    bend = {'smile': 0.22, 'flat': 0.05, 'frown': -0.2}[shape] * w
    pts = []
    for i in range(41):
        t = i / 40 - 0.5
        x = cx + t * w
        y = cy + bend * (1 - (2 * t) ** 2) - bend * 0.5
        pts.append(((x - bx0) * S, (y - by0) * S))
    d.line(pts, fill=tuple(color) + (255,), width=int(thick * S), joint='curve')
    r = thick * S / 2
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - r, py - r, px + r, py + r], fill=tuple(color) + (255,))
    small = np.array(big.resize((bw, bh), Image.LANCZOS))
    out = np.zeros((H, W, 4), np.uint8)
    out[by0:by0 + bh, bx0:bx0 + bw] = small
    return out


def donor_mouth(p, opts, did, W, H):
    o = next(x for x in opts if x['id'] == did)
    c = on_canvas(load(p, o, 'closed'), o['closed'], W, H)
    op = on_canvas(load(p, o, 'open'), o['open'], W, H)
    x0, y0, x1, y1 = mouth_box(c, op)
    pad = 8
    region = c[y0 - pad:y1 + pad, x0 - pad:x1 + pad].copy()
    # 只留下最大的一塊（嘴巴），去掉鼻子等
    lab, n = ndimage.label(region[..., 3] > 30)
    if n > 1:
        sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
        keep = 1 + int(np.argmax(sizes))
        mask = ndimage.binary_dilation(lab == keep, iterations=2)
        region[~mask] = 0
    return region


def paste(dst, src, cx, top):
    h, w = src.shape[:2]
    x, y = int(round(cx - w / 2)), int(round(top))
    a = src[..., 3:4] / 255.0
    dst[y:y + h, x:x + w, :3] = (src[..., :3] * a + dst[y:y + h, x:x + w, :3] * (1 - a)).astype(np.uint8)
    dst[y:y + h, x:x + w, 3] = np.maximum(dst[y:y + h, x:x + w, 3], src[..., 3])


def crop_save(p, o, s, layer):
    ys, xs = np.where(layer[..., 3] > 0)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    Image.fromarray(layer[y0:y1, x0:x1]).save(f'packs/{p}/face_{o["id"]}_{s}.webp', 'WEBP', lossless=True)
    o[s].update({'x': int(x0), 'y': int(y0), 'w': int(x1 - x0), 'h': int(y1 - y0)})


for p in [x['id'] for x in json.load(open('packs/index.json', encoding='utf-8'))]:
    path = f'packs/{p}/parts.json'
    raw = open(path, encoding='utf-8').read()
    pack = json.loads(raw)
    W, H = pack['canvas']
    opts = pack['cats']['face']['opts']
    fixed = []
    for o in opts:
        c = on_canvas(load(p, o, 'closed'), o['closed'], W, H)
        op = on_canvas(load(p, o, 'open'), o['open'], W, H)
        box = mouth_box(c, op)
        if not box or has_mouth(c, box):
            continue
        shape = SHAPE.get(o['name'], 'smile')
        if p in DONOR:
            m = donor_mouth(p, opts, DONOR[p][shape], W, H)
            if shape == 'frown' and DONOR[p]['frown'] == DONOR[p]['flat']:
                m = m[::-1].copy()
            x0, y0, x1, y1 = box
            add = np.zeros((H, W, 4), np.uint8)
            paste(add, m, (x0 + x1) / 2, y0 + 2)
        else:
            px = op[box[1]:box[3] + 1, box[0]:box[2] + 1]
            solid = px[px[..., 3] > 200][:, :3]
            lum = solid @ np.array([.3, .59, .11])
            color = np.median(solid[lum <= np.percentile(lum, 15)], axis=0).astype(int)
            add = draw_line(W, H, box, shape, color, 3.6)
        for s in ('closed', 'blink'):
            layer = on_canvas(load(p, o, s), o[s], W, H)
            if has_mouth(layer, box):
                continue
            a = add[..., 3:4] / 255.0
            layer[..., :3] = (add[..., :3] * a + layer[..., :3] * (1 - a)).astype(np.uint8)
            layer[..., 3] = np.maximum(layer[..., 3], add[..., 3])
            crop_save(p, o, s, layer)
        fixed.append(f'{o["id"]}{o["name"]}({shape})')
    if fixed:
        compact = raw.lstrip().startswith('{"') and '\n' not in raw.strip()
        txt = json.dumps(pack, ensure_ascii=False, separators=(',', ':')) if compact else json.dumps(pack, ensure_ascii=False, indent=1)
        open(path, 'w', encoding='utf-8', newline='\n').write(txt)
    print(p, '補上閉嘴：', '、'.join(fixed) or '（都有嘴巴，不用補）')
