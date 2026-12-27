#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把两份 CSV 转成页面数据 src/deck_data.js（零依赖，只用标准库）。

    python task/tools/build_deck.py              读 02-inputs/cards.csv 与 foes.csv，写 03-reference/src/deck_data.js
    python task/tools/build_deck.py --emit-csv   由脚本内置牌表写出两份 CSV（02-inputs/）
    python task/tools/build_deck.py --out 路径    指定 deck_data.js 的输出路径
    python task/tools/build_deck.py --check      只校验两份 CSV，不写任何文件

取值范围（校验不通过即报错退出）：
    cards.csv  表头 id,name,cost,kind,value；id 非空且不重复；name 非空；cost 为 1–4 的整数；
               kind 只取 attack / shield / burn / vuln；value 为 1–99 的整数；至少 4 张牌；
               至少有一张 value 为 6 的攻击牌（验收路径要用）。
    foes.csv   表头 stage,foe_hp,pattern；stage 依次为 1、2、3；foe_hp 为不小于 1 的整数；
               pattern 用 | 分隔，每项是「攻击」「防御」「蓄力」之一紧跟 1–99 的整数；
               蓄力 N 的下一项（循环看）必须是攻击 N。
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

TASK_DIR = Path(__file__).resolve().parent.parent
CARDS_CSV = TASK_DIR / '02-inputs' / 'cards.csv'
FOES_CSV = TASK_DIR / '02-inputs' / 'foes.csv'
DECK_JS = TASK_DIR / '03-reference' / 'src' / 'deck_data.js'

CARD_HEADER = ['id', 'name', 'cost', 'kind', 'value']
FOE_HEADER = ['stage', 'foe_hp', 'pattern']
KINDS = ('attack', 'shield', 'burn', 'vuln')
INTENT_WORDS = (('攻击', 'attack'), ('防御', 'defend'), ('蓄力', 'charge'))
STAGES = (1, 2, 3)

# 内置牌表：牌名与数值均为本单自拟（虚构）。
CARDS = [
    ('c01', '余烬撒播', 1, 'burn', 2),
    ('c02', '火星引线', 1, 'burn', 1),
    ('c03', '陶土垒壁', 1, 'shield', 3),
    ('c04', '短槌敲击', 1, 'attack', 4),
    ('c05', '裂纹标记', 1, 'vuln', 1),
    ('c06', '旧伤揭起', 1, 'vuln', 1),
    ('c07', '重锤贯击', 2, 'attack', 6),
    ('c08', '铁钎突刺', 1, 'attack', 3),
    ('c09', '泼油引火', 1, 'burn', 2),
    ('c10', '侧身肘击', 1, 'attack', 4),
    ('c11', '铁板横挡', 1, 'shield', 4),
    ('c12', '落锤砸击', 2, 'attack', 5),
]

# 内置敌方数值：三关，意图序列固定，循环使用。
FOES = [
    (1, 27, '攻击4|蓄力4|攻击4|防御3|攻击3|防御4'),
    (2, 36, '攻击5|防御4|蓄力4|攻击4|攻击4|防御5'),
    (3, 44, '攻击5|攻击4|蓄力5|攻击5|防御5|攻击4'),
]


class DataError(ValueError):
    """CSV 不合取值范围。"""


def _int(text, low, high, what):
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise DataError('%s 不是整数：%r' % (what, text))
    if not low <= value <= high:
        raise DataError('%s 超出 %d–%d：%d' % (what, low, high, value))
    return value


def parse_cards(rows):
    """rows 是 csv.reader 读出的全部行（含表头）。返回 [{id,name,cost,kind,value}]。"""
    if not rows or rows[0] != CARD_HEADER:
        raise DataError('cards.csv 表头必须是 %s' % ','.join(CARD_HEADER))
    cards = []
    seen = set()
    for line_no, row in enumerate(rows[1:], start=2):
        if len(row) != 5:
            raise DataError('cards.csv 第 %d 行列数不是 5' % line_no)
        cid, name, cost, kind, value = row
        if not cid or cid in seen:
            raise DataError('cards.csv 第 %d 行 id 为空或重复：%r' % (line_no, cid))
        seen.add(cid)
        if not name:
            raise DataError('cards.csv 第 %d 行 name 为空' % line_no)
        if kind not in KINDS:
            raise DataError('cards.csv 第 %d 行 kind 只能是 %s：%r' % (line_no, '/'.join(KINDS), kind))
        cards.append({
            'id': cid,
            'name': name,
            'cost': _int(cost, 1, 4, 'cards.csv 第 %d 行 cost' % line_no),
            'kind': kind,
            'value': _int(value, 1, 99, 'cards.csv 第 %d 行 value' % line_no),
        })
    if len(cards) < 4:
        raise DataError('cards.csv 至少要 4 张牌')
    if not any(c['kind'] == 'attack' and c['value'] == 6 for c in cards):
        raise DataError('cards.csv 缺少 value 为 6 的攻击牌')
    return cards


def parse_pattern(text):
    """把「攻击4|蓄力4|攻击4」解析成 [('attack', 4), ('charge', 4), ('attack', 4)]。"""
    items = []
    for piece in text.split('|'):
        for word, kind in INTENT_WORDS:
            if piece.startswith(word):
                items.append((kind, _int(piece[len(word):], 1, 99, 'pattern 里的 %r' % piece)))
                break
        else:
            raise DataError('pattern 只能由「攻击/防御/蓄力+数值」用 | 分隔：%r' % piece)
    if not items:
        raise DataError('pattern 不能为空')
    for i, (kind, value) in enumerate(items):
        if kind == 'charge':
            nxt_kind, nxt_value = items[(i + 1) % len(items)]
            if nxt_kind != 'attack' or nxt_value != value:
                raise DataError('蓄力 %d 的下一项必须是攻击 %d' % (value, value))
    return items


def parse_foes(rows):
    """rows 是 csv.reader 读出的全部行（含表头）。返回 [{stage,hp,pattern}]。"""
    if not rows or rows[0] != FOE_HEADER:
        raise DataError('foes.csv 表头必须是 %s' % ','.join(FOE_HEADER))
    foes = []
    for line_no, row in enumerate(rows[1:], start=2):
        if len(row) != 3:
            raise DataError('foes.csv 第 %d 行列数不是 3' % line_no)
        stage, hp, pattern = row
        foes.append({
            'stage': _int(stage, 1, 99, 'foes.csv 第 %d 行 stage' % line_no),
            'hp': _int(hp, 1, 999, 'foes.csv 第 %d 行 foe_hp' % line_no),
            'pattern': parse_pattern(pattern),
        })
    if tuple(f['stage'] for f in foes) != STAGES:
        raise DataError('foes.csv 的 stage 必须依次是 1、2、3')
    return foes


def read_csv(path):
    with open(str(path), 'r', encoding='utf-8', newline='') as handle:
        return list(csv.reader(handle))


def load_cards(path):
    return parse_cards(read_csv(path))


def load_foes(path):
    return parse_foes(read_csv(path))


def render_cards_csv(cards=None):
    """由牌表（默认内置表）生成 cards.csv 的全文，LF 换行。"""
    rows = [CARD_HEADER]
    for card in (cards or [dict(zip(CARD_HEADER, row)) for row in CARDS]):
        rows.append([card['id'], card['name'], card['cost'], card['kind'], card['value']])
    return _csv_text(rows)


def render_foes_csv(foes=None):
    """由敌方表（默认内置表）生成 foes.csv 的全文，LF 换行。"""
    rows = [FOE_HEADER]
    for foe in (foes or [{'stage': s, 'hp': h, 'pattern': parse_pattern(p)} for s, h, p in FOES]):
        pattern = '|'.join('%s%d' % (dict((k, w) for w, k in INTENT_WORDS)[t], v) for t, v in foe['pattern'])
        rows.append([foe['stage'], foe['hp'], pattern])
    return _csv_text(rows)


def _csv_text(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator='\n')
    writer.writerows(rows)
    return buffer.getvalue()


def render_deck_js(cards, foes):
    """生成 src/deck_data.js 的全文：经典脚本，把数据挂在 window.DUEL_DATA 上。"""
    lines = [
        '/* 由 task/tools/build_deck.py 生成，请勿手改。',
        ' * 源数据：task/02-inputs/cards.csv、task/02-inputs/foes.csv',
        ' */',
        '(function (root) {',
        "  'use strict';",
        '  root.DUEL_DATA = {',
        '    cards: [',
    ]
    for i, card in enumerate(cards):
        tail = ',' if i < len(cards) - 1 else ''
        lines.append('      { "id": %s, "name": %s, "cost": %d, "kind": %s, "value": %d }%s' % (
            json.dumps(card['id'], ensure_ascii=False), json.dumps(card['name'], ensure_ascii=False),
            card['cost'], json.dumps(card['kind']), card['value'], tail))
    lines.append('    ],')
    lines.append('    foes: [')
    for i, foe in enumerate(foes):
        tail = ',' if i < len(foes) - 1 else ''
        pattern = ', '.join('{ "type": %s, "value": %d }' % (json.dumps(t), v) for t, v in foe['pattern'])
        lines.append('      { "stage": %d, "hp": %d, "pattern": [%s] }%s' % (
            foe['stage'], foe['hp'], pattern, tail))
    lines.extend([
        '    ]',
        '  };',
        '})(window);',
        '',
    ])
    return '\n'.join(lines)


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description='由两份 CSV 生成 src/deck_data.js')
    parser.add_argument('--emit-csv', action='store_true', help='由内置牌表写出两份 CSV')
    parser.add_argument('--check', action='store_true', help='只校验，不写文件')
    parser.add_argument('--out', default=str(DECK_JS), help='deck_data.js 的输出路径')
    args = parser.parse_args(argv)

    if args.emit_csv:
        write_text(CARDS_CSV, render_cards_csv())
        write_text(FOES_CSV, render_foes_csv())
        print('已写出 %s' % CARDS_CSV.name)
        print('已写出 %s' % FOES_CSV.name)

    cards = load_cards(CARDS_CSV)
    foes = load_foes(FOES_CSV)
    if args.check:
        print('校验通过：%d 张牌，%d 关' % (len(cards), len(foes)))
        return 0
    out = Path(args.out)
    write_text(out, render_deck_js(cards, foes))
    print('已写出 %s（%d 张牌，%d 关）' % (out.name, len(cards), len(foes)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
