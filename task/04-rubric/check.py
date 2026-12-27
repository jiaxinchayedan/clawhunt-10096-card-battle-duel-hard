#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""04-rubric/check.py —— 「炉烬三关」自动判定。

    python 04-rubric/check.py                 （在 task/ 目录下）
    python 路径/task/04-rubric/check.py        （在任何目录下；路径按脚本自身位置解析）

三类检查，每条一个断言：
    S1–S11   结构与运行检查
    R1–R8    规则级断言：期望值按需求原文手工推导，写成本文件里的字面量，不经规则模型、不读 CSV
    V1–V3、F1–F5、Q1–Q3   11 条判据
用 file:// 与本地静态服务各打开一次；每条检查在两种方式下都成立才判通过。
任一条失败即以非零码退出。不读墙上时钟，不联网；输出不含时间、端口与绝对路径。
"""
import sys

sys.dont_write_bytecode = True
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, 'reconfigure', None)
    if _reconfigure is not None:
        _reconfigure(encoding='utf-8', newline='\n')

import csv
import importlib.util
import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RUBRIC_DIR = Path(__file__).resolve().parent
TASK_DIR = RUBRIC_DIR.parent
REPO_DIR = TASK_DIR.parent
REF_DIR = TASK_DIR / '03-reference'
BRIEF = TASK_DIR / '01-brief' / '需求原文.md'
CARDS_CSV = TASK_DIR / '02-inputs' / 'cards.csv'
FOES_CSV = TASK_DIR / '02-inputs' / 'foes.csv'
RUBRIC_MD = RUBRIC_DIR / 'rubric.md'
LICENSES = TASK_DIR / '05-licenses' / '来源与授权.md'
BUILD_DECK = TASK_DIR / 'tools' / 'build_deck.py'
GAME_JS = REF_DIR / 'src' / 'game.js'
DECK_JS = REF_DIR / 'src' / 'deck_data.js'

VIEWPORT = (1280, 720)
REQUIRED_FILES = [
    'README.md',
    '.gitattributes',
    'task/01-brief/需求原文.md',
    'task/02-inputs/cards.csv',
    'task/02-inputs/foes.csv',
    'task/02-inputs/参考图-牌桌.svg',
    'task/03-reference/index.html',
    'task/03-reference/src/deck_data.js',
    'task/03-reference/src/game.js',
    'task/03-reference/assets/table.css',
    'task/03-reference/README.md',
    'task/04-rubric/rubric.md',
    'task/04-rubric/check.py',
    'task/05-licenses/来源与授权.md',
    'task/tools/build_deck.py',
]
FOUR_PARTS = ['task/01-brief', 'task/02-inputs', 'task/03-reference', 'task/04-rubric']
# S1 清点多余文件时忽略的路径：版本库目录、Python 字节码缓存、操作系统副产物。
IGNORED_PARTS = {'.git', '__pycache__'}
IGNORED_NAMES = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}
TEXT_SUFFIXES = {'.md', '.csv', '.svg', '.html', '.js', '.css', '.py', '.json', '.txt'}
KIND_LABEL = {'attack': '攻击', 'shield': '护盾', 'burn': '灼烧', 'vuln': '易伤'}
INTENT_LABEL = {'attack': '攻击', 'defend': '防御', 'charge': '蓄力'}
INTENT_WORD = {'攻击': 'attack', '防御': 'defend', '蓄力': 'charge'}
WORD_OF_INTENT = {v: k for k, v in INTENT_WORD.items()}
BITMAP_RE = re.compile(r'\.(png|jpe?g|gif|webp|bmp)([?#]|$)', re.I)

# 需求原文「对局日志格式」的逐字模板：每行日志必须整行匹配其中一条。
LOG_PREFIX = r'^S[1-3]T[1-9][0-9]* '
LOG_TEMPLATES = [
    ('打出攻击牌', re.compile(LOG_PREFIX + r'打出 (?P<name>[^（]+)（费用 (?P<cost>[1-4])）：攻击 (?P<value>[1-9][0-9]*)'
                                     r'(?:\+易伤 (?P<vuln>[1-9][0-9]*))? → 敌方护盾抵消 (?P<a>[0-9]+)，敌方生命 -(?P<h>[0-9]+)$')),
    ('打出护盾牌', re.compile(LOG_PREFIX + r'打出 [^（]+（费用 [1-4]）：护盾 \+[1-9][0-9]*，当前 [0-9]+$')),
    ('打出灼烧牌', re.compile(LOG_PREFIX + r'打出 [^（]+（费用 [1-4]）：灼烧 \+[1-9][0-9]*，当前 [0-9]+$')),
    ('打出易伤牌', re.compile(LOG_PREFIX + r'打出 [^（]+（费用 [1-4]）：易伤 \+[1-9][0-9]*，当前 [0-9]+$')),
    ('结束回合', re.compile(LOG_PREFIX + r'结束回合$')),
    ('灼烧结算', re.compile(LOG_PREFIX + r'灼烧结算：敌方生命 -(?P<d>[1-9][0-9]*)，灼烧 (?P<before>[1-9][0-9]*)→(?P<after>[0-9]+)$')),
    ('敌方攻击', re.compile(LOG_PREFIX + r'敌方行动：攻击 (?P<damage>[1-9][0-9]*)(?:（蓄力翻倍）)?'
                                   r' → 护盾抵消 (?P<a>[0-9]+)，玩家生命 -(?P<h>[0-9]+)$')),
    ('敌方防御', re.compile(LOG_PREFIX + r'敌方行动：防御 (?P<value>[1-9][0-9]*) → 敌方护盾 (?P<shield>[0-9]+)$')),
    ('敌方蓄力', re.compile(LOG_PREFIX + r'敌方行动：蓄力 [1-9][0-9]* → 下回合攻击伤害 ×2$')),
    ('护盾清零', re.compile(LOG_PREFIX + r'护盾清零：(?P<shield>[0-9]+)→0；易伤 (?P<before>[0-9]+)→(?P<after>[0-9]+)$')),
    ('补牌', re.compile(LOG_PREFIX + r'补牌：(?:抽到 [^（、]+(?:、[^（、]+)*'
                               r'(?:（牌库抽空，弃牌堆 (?P<k>[1-9][0-9]*) 张整堆放回牌库底）)?|手牌已满，未抽牌)$')),
    ('过关', re.compile(LOG_PREFIX + r'敌方生命归零，过关$')),
    ('换关', re.compile(LOG_PREFIX + r'进入第 [1-3] 关：护盾、灼烧、易伤、敌方护盾与蓄力清零，能量回到 4，'
                               r'牌库恢复初始牌序并重新发 4 张$')),
    ('胜利', re.compile(LOG_PREFIX + r'三关全清，胜利$')),
    ('失败', re.compile(LOG_PREFIX + r'玩家生命归零，失败$')),
]

# 需求原文 R1–R8 正文里写死的关键句（含常量）。S11 逐句核对。
R_SENTENCES = {
    1: ['牌库就是上面牌表的 12 张牌，牌序固定'],
    2: ['玩家生命 24；能量上限 4'],
    3: ['玩家护盾在回合结束结算的步骤 ③ 清零', '灼烧的回合末伤害不经过敌方护盾'],
    4: ['灼烧层数只在步骤 ① 减，步骤 ③ 不重复减'],
    5: ['伤害等于牌面 value 加敌方当前易伤层数'],
    6: ['敌方实际伤害是 2 × N', '蓄力标记随之清除，不带入下一关'],
    7: ['手牌上限 4 张', '没打出的手牌留在手上'],
    8: ['三关敌方生命依次是 27、36、44', '玩家生命保持不变'],
}

# 规则级断言 R1–R8 的期望值：按需求原文手工推导的字面量。
R1_HAND = [
    {'id': 'c01', 'name': '余烬撒播', 'cost': 1, 'kind': 'burn', 'value': 2},
    {'id': 'c02', 'name': '火星引线', 'cost': 1, 'kind': 'burn', 'value': 1},
    {'id': 'c03', 'name': '陶土垒壁', 'cost': 1, 'kind': 'shield', 'value': 3},
    {'id': 'c04', 'name': '短槌敲击', 'cost': 1, 'kind': 'attack', 'value': 4},
]
R1_IDS = ['c01', 'c02', 'c03', 'c04']
R1_FACE = {'cost': ['1', '1', '1', '1'], 'kind': ['灼烧', '灼烧', '护盾', '攻击'], 'value': ['2', '1', '3', '4']}
# R2：路径 A 每个时刻的 (energy, burn, shield, vuln, foeHp, 手牌 id, 弃牌读数)
R2_STEPS = [
    ('A.init', 'A1', (4, 0, 0, 0, 27), ['c01', 'c02', 'c03', 'c04'], '0'),
    ('A2', 'A2p', (3, 2, 0, 0, 27), ['c02', 'c03', 'c04'], '1'),
    ('A3', 'A3p', (2, 3, 0, 0, 27), ['c03', 'c04'], '2'),
    ('A4', 'A5', (1, 3, 3, 0, 27), ['c04'], '3'),
    ('A8', 'A8p', (3, 2, 0, 1, 24), ['c04', 'c06', 'c07'], '4'),
    ('A9', 'A10', (2, 2, 0, 2, 24), ['c04', 'c07'], '5'),
    ('A11', 'A11p', (0, 2, 0, 2, 16), ['c04'], '6'),
    ('A12', 'A12p', (0, 2, 0, 2, 16), ['c04'], '6'),
]
R6_INTENTS = [('attack', 4, False), ('charge', 4, False), ('attack', 4, True), ('defend', 3, False),
              ('attack', 3, False), ('defend', 4, False), ('attack', 4, False), ('charge', 4, False),
              ('attack', 4, True)]
R6_HP = [20, 20, 12, 12, 9, 9, 5, 5, 0]
R6_SHIELD = {4: '3', 6: '4'}
R6_BURN_KILL_BEFORE = {'type': 'attack', 'value': 4, 'boosted': True}
R6_BURN_KILL_AFTER = {'type': 'attack', 'value': 5, 'boosted': False}
R7_B13_LOG = 'S1T4 补牌：抽到 余烬撒播（牌库抽空，弃牌堆 9 张整堆放回牌库底）'
R7_D_LOG = 'S2T3 补牌：抽到 铁板横挡、落锤砸击、余烬撒播、陶土垒壁（牌库抽空，弃牌堆 10 张整堆放回牌库底）'
R8_E12 = {'stage': 2, 'turn': 1, 'foeHp': 36, 'shield': 0, 'burn': 0, 'vuln': 0, 'energy': 4, 'playerHp': 23,
          'intent': {'type': 'attack', 'value': 5, 'boosted': False}}
R8_LOST_LOG = ['S1T9 敌方行动：攻击 8（蓄力翻倍） → 护盾抵消 0，玩家生命 -5', 'S1T9 玩家生命归零，失败']


# --------------------------------------------------------------------------
# 输入数据
# --------------------------------------------------------------------------

def read_cards():
    with open(str(CARDS_CSV), 'r', encoding='utf-8', newline='') as handle:
        rows = list(csv.reader(handle))
    return [{'id': r[0], 'name': r[1], 'cost': int(r[2]), 'kind': r[3], 'value': int(r[4])} for r in rows[1:]]


def read_foes():
    foes = {}
    with open(str(FOES_CSV), 'r', encoding='utf-8', newline='') as handle:
        rows = list(csv.reader(handle))
    for stage, hp, pattern in rows[1:]:
        items = []
        for piece in pattern.split('|'):
            items.append((INTENT_WORD[piece[:2]], int(piece[2:])))
        foes[int(stage)] = {'hp': int(hp), 'pattern': items}
    return foes


def read_text(path):
    return path.read_text(encoding='utf-8')


def read_deck_js():
    """按生成格式解析 src/deck_data.js，返回 (cards, foes)。"""
    text = read_text(DECK_JS)
    cards = [{'id': m[0], 'name': m[1], 'cost': int(m[2]), 'kind': m[3], 'value': int(m[4])}
             for m in re.findall(r'\{\s*"id":\s*"([^"]+)",\s*"name":\s*"([^"]+)",\s*"cost":\s*(\d+),'
                                 r'\s*"kind":\s*"(\w+)",\s*"value":\s*(\d+)\s*\}', text)]
    foes = {}
    for stage, hp, body in re.findall(r'\{\s*"stage":\s*(\d+),\s*"hp":\s*(\d+),\s*"pattern":\s*\[([^\]]*)\]\s*\}', text):
        foes[int(stage)] = {'hp': int(hp),
                            'pattern': [(t, int(v)) for t, v in re.findall(r'"type":\s*"(\w+)",\s*"value":\s*(\d+)', body)]}
    return cards, foes


def pattern_text(items):
    return '|'.join('%s%d' % (WORD_OF_INTENT[kind], value) for kind, value in items)


# --------------------------------------------------------------------------
# 规则参考模型：按需求原文 R1–R8 独立实现一遍，用来逐步复核页面。
# 它与页面由同一作者按同一份需求原文写成：能查出实现分歧，查不出共同误读。
# --------------------------------------------------------------------------

class DuelModel:
    PLAYER_HP = 24
    ENERGY = 4
    HAND_SIZE = 4
    STAGES = 3

    def __init__(self, cards, foes):
        self.cards = [dict(c) for c in cards]
        self.foes = foes
        self.playerHp = self.PLAYER_HP
        self.status = 'playing'
        self._enter(1)

    def _intent(self):
        pattern = self.foes[self.stage]['pattern']
        kind, value = pattern[(self.turn - 1) % len(pattern)]
        return {'type': kind, 'value': value, 'boosted': kind == 'attack' and self.charged}

    def _enter(self, stage):
        self.stage = stage
        self.turn = 1
        self.foeHp = self.foes[stage]['hp']
        self.shield = 0
        self.burn = 0
        self.vuln = 0
        self.foeShield = 0
        self.charged = False
        self.energy = self.ENERGY
        self.deck = [dict(c) for c in self.cards]
        self.discard = []
        self.hand = []
        self._refill()
        self.intent = self._intent()

    def _refill(self):
        while len(self.hand) < self.HAND_SIZE:
            if not self.deck:
                if not self.discard:
                    break
                self.deck = self.deck + self.discard
                self.discard = []
            self.hand.append(self.deck.pop(0))

    def _cleared(self):
        self.foeHp = 0
        if self.stage >= self.STAGES:
            self.status = 'won'
        else:
            self._enter(self.stage + 1)

    def play(self, card_id):
        if self.status != 'playing':
            return
        for index, card in enumerate(self.hand):
            if card['id'] == card_id:
                break
        else:
            return
        if card['cost'] > self.energy:
            return
        self.energy -= card['cost']
        self.hand.pop(index)
        self.discard.append(card)
        if card['kind'] == 'attack':
            damage = card['value'] + self.vuln
            absorbed = min(self.foeShield, damage)
            self.foeShield -= absorbed
            self.foeHp -= damage - absorbed
        elif card['kind'] == 'shield':
            self.shield += card['value']
        elif card['kind'] == 'burn':
            self.burn += card['value']
        elif card['kind'] == 'vuln':
            self.vuln += card['value']
        if self.foeHp <= 0:
            self._cleared()

    def end_turn(self):
        if self.status != 'playing':
            return
        if self.burn > 0:
            self.foeHp -= self.burn
            self.burn -= 1
            if self.foeHp <= 0:
                self._cleared()
                return
        self.foeShield = 0
        intent = self.intent
        if intent['type'] == 'attack':
            damage = intent['value'] * (2 if self.charged else 1)
            absorbed = min(self.shield, damage)
            self.shield -= absorbed
            self.playerHp -= damage - absorbed
            self.charged = False
        elif intent['type'] == 'defend':
            self.foeShield = intent['value']
            self.charged = False
        else:
            self.charged = True
        if self.playerHp <= 0:
            self.playerHp = 0
            self.status = 'lost'
            return
        self.shield = 0
        self.vuln = max(0, self.vuln - 1)
        self.energy = self.ENERGY
        self._refill()
        self.turn += 1
        self.intent = self._intent()

    def snapshot(self):
        return {
            'playerHp': self.playerHp,
            'foeHp': self.foeHp,
            'energy': self.energy,
            'hand': [dict(c) for c in self.hand],
            'shield': self.shield,
            'burn': self.burn,
            'vuln': self.vuln,
            'intent': dict(self.intent),
            'turn': self.turn,
            'stage': self.stage,
            'status': self.status,
        }


# --------------------------------------------------------------------------
# 八条固定到达路径（牌用 id）。动作：牌 id = 点这张手牌；'end' = 点「结束回合」；
# 'probe' = 只读界面；'again' = 立刻在上一次点击的坐标再点一次；'unlock' = 等输入锁过期。
# --------------------------------------------------------------------------

PATH_A = [
    ('A1', 'probe'), ('A2', 'c01'), ('A2p', 'probe'), ('A3', 'c02'), ('A3p', 'probe'), ('A4', 'c03'), ('A5', 'probe'),
    ('A6', 'end'), ('A7', 'probe'),
    ('A8', 'c05'), ('A8p', 'probe'), ('A9', 'c06'), ('A10', 'probe'),
    ('A11', 'c07'), ('A11p', 'probe'), ('A12', 'c04'), ('A12p', 'probe'), ('A13', 'probe'),
    ('A14', 'end'), ('A15', 'probe'), ('A16', 'end'),
]
PATH_B = [
    ('B1', 'c01'), ('B2', 'c02'), ('B3', 'c03'), ('B4', 'end'), ('B4p', 'probe'),
    ('B5', 'c05'), ('B6', 'c06'), ('B7', 'c07'), ('B8', 'end'), ('B8p', 'probe'),
    ('B9', 'c08'), ('B10', 'c10'), ('B11', 'end'), ('B12', 'c11'), ('B13', 'end'), ('B14', 'probe'),
    ('B15', 'c04'), ('B16', 'probe'),
]
PATH_C = []
for _i in range(18):
    PATH_C.append(('C%d' % (_i + 1), 'probe' if _i % 2 == 0 else 'end'))
    if _i == 1:
        PATH_C.append(('C2p', 'probe'))
PATH_C += [('C18p', 'probe'), ('C19', 'end'), ('C20', 'c01')]
PATH_E = [('E%d' % (i + 1), a) for i, a in enumerate(
    ['c01', 'c02', 'c03', 'end', 'c05', 'c06', 'c07', 'end', 'c04', 'c08', 'c09', 'c10', 'end'])] + [('E13p', 'probe')]
PATH_F = [('F%d' % (i + 1), a) for i, a in enumerate(
    ['c01', 'c02', 'c03', 'end', 'c05', 'c06', 'c07', 'end', 'c04', 'c08', 'c10',
     'again', 'unlock', 'probe', 'c03', 'probe'])]
PATH_G = [('G%d' % (i + 1), a) for i, a in enumerate(
    ['c01', 'c02', 'c03', 'c04', 'end', 'c05', 'c07', 'c08', 'end', 'c09', 'c10',
     'probe', 'end', 'again', 'unlock', 'probe'])]
PATH_H = [('H%d' % (i + 1), a) for i, a in enumerate(
    ['c01', 'c02', 'c03', 'c04', 'end', 'c05', 'c07', 'c08', 'end', 'c09', 'c10', 'end',
     'c01', 'c03', 'c04', 'end', 'c02', 'c05', 'c07', 'end', 'probe', 'c06', 'probe', 'end', 'probe'])]

D_TURNS = [
    (1, 1, ['c01', 'c02', 'c03', 'c04']), (1, 2, ['c05', 'c07', 'c08']), (1, 3, ['c09', 'c10']),
    (2, 1, ['c01', 'c03', 'c04']), (2, 2, ['c02', 'c05', 'c07']), (2, 3, ['c06', 'c08', 'c09', 'c10']),
    (2, 4, ['c11', 'c12', 'c03']), (2, 5, ['c01', 'c04']),
    (3, 1, ['c01', 'c03', 'c04']), (3, 2, ['c02', 'c05', 'c07']), (3, 3, ['c06', 'c08', 'c09', 'c10']),
    (3, 4, ['c11', 'c01', 'c03']), (3, 5, ['c12', 'c04', 'c02']),
]
D_PROBES_AFTER = {'D.S2T3.c10': 'D.S2T3.pre', 'D.S2T3.end': 'D.S2T4.pre', 'D.S3T5.end': 'D.S3T5.post'}


def _path_d():
    steps = []
    for stage, turn, cards in D_TURNS:
        for card in cards:
            steps.append(('D.S%dT%d.%s' % (stage, turn, card), card))
        steps.append(('D.S%dT%d.end' % (stage, turn), 'end'))
    out = []
    for label, action in steps:
        out.append((label, action))
        if label in D_PROBES_AFTER:
            out.append((D_PROBES_AFTER[label], 'probe'))
    return out


PATH_D = _path_d()
PATHS = [('A', PATH_A), ('B', PATH_B), ('C', PATH_C), ('D', PATH_D), ('E', PATH_E), ('F', PATH_F),
         ('G', PATH_G), ('H', PATH_H)]
MODEL_ACTIONS = ('end',)  # 其余动作（牌 id、'again'、'unlock'、'probe'）里只有牌 id 会改变模型状态

PROBE_JS = """() => {
  const rect = (el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const text = (id) => document.getElementById(id).textContent.trim();
  const shown = (id) => getComputedStyle(document.getElementById(id)).display !== 'none';
  const all = Array.from(document.querySelectorAll('*'));
  return {
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
    table: rect(document.getElementById('table')),
    intentCard: rect(document.getElementById('intent-card')),
    hand: rect(document.getElementById('hand')),
    foePanel: rect(document.getElementById('foe-panel')),
    burnLabel: text('foe-burn-count'),
    vulnLabel: text('foe-vuln-count'),
    burnRect: rect(document.getElementById('foe-burn-count')),
    vulnRect: rect(document.getElementById('foe-vuln-count')),
    foeShield: text('foe-shield-count'),
    playerShield: text('player-shield'),
    playerHp: text('player-hp'),
    foeHp: text('foe-hp'),
    energy: text('energy-now'),
    stageTurn: text('stage-turn'),
    intentType: text('intent-type'),
    intentValue: text('intent-value'),
    intentBoost: shown('intent-boost'),
    deck: text('deck-count'),
    discard: text('discard-count'),
    locked: document.body.getAttribute('data-locked'),
    cards: Array.from(document.querySelectorAll('#hand .card')).map((el) => ({
      id: el.getAttribute('data-card-id'),
      rect: rect(el),
      cost: el.querySelector('.card-cost').textContent.trim(),
      name: el.querySelector('.card-name').textContent.trim(),
      kind: el.querySelector('.card-kind').textContent.trim(),
      value: el.querySelector('.card-value').textContent.trim()
    })),
    media: document.querySelectorAll('img, canvas, video, svg, picture, object, embed').length,
    bitmapBackgrounds: all.filter((el) =>
      /url\\([^)]*\\.(png|jpe?g|gif|webp|bmp)[^)]*\\)/i.test(getComputedStyle(el).backgroundImage)).length
  };
}"""

UNLOCKED_JS = "() => document.body.getAttribute('data-locked') !== '1'"


class Run:
    """一种打开方式下跑完八条路径的记录。"""

    def __init__(self, mode, base):
        self.mode = mode
        self.base = base
        self.snaps = {}
        self.probes = {}
        self.locks = {}
        self.loads = []
        self.console_errors = []
        self.errors = []

    def _why(self):
        return '; '.join(self.errors) or '路径没有跑完'

    def snap(self, label):
        if label not in self.snaps:
            raise AssertionError('%s 方式下缺少快照 %s（%s）' % (self.mode, label, self._why()))
        return self.snaps[label]

    def probe(self, label):
        if label not in self.probes:
            raise AssertionError('%s 方式下缺少界面读数 %s（%s）' % (self.mode, label, self._why()))
        return self.probes[label]

    def external_requests(self):
        out = []
        for load in self.loads:
            for url in load:
                if url.startswith(self.base) or url.startswith(('data:', 'about:', 'blob:')):
                    continue
                out.append(url)
        return out

    def bitmap_requests(self):
        return [url for load in self.loads for url in load if BITMAP_RE.search(url)]


def state_of(page):
    return page.evaluate('() => window.__DUEL_STATE__')


def center_of(page, selector):
    box = page.locator(selector).bounding_box()
    if box is None:
        raise RuntimeError('找不到可点击的元素：%s' % selector)
    return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2


def play_paths(page, run):
    for name, steps in PATHS:
        try:
            run.loads.append([])
            page.goto(run.base + 'index.html', wait_until='load')
            page.wait_for_function('() => !!window.__DUEL_STATE__')
            run.snaps[name + '.init'] = state_of(page)
            last = None
            for label, action in steps:
                if action == 'again':
                    run.locks[label] = page.evaluate("() => document.body.getAttribute('data-locked')")
                    page.mouse.click(last[0], last[1])
                else:
                    page.wait_for_function(UNLOCKED_JS)
                    if action == 'unlock':
                        pass
                    elif action == 'probe':
                        page.mouse.move(4, 4)
                        run.probes[label] = page.evaluate(PROBE_JS)
                        run.snaps[label] = state_of(page)
                        continue
                    elif action == 'end':
                        last = center_of(page, '#end-turn')
                        page.mouse.click(last[0], last[1])
                    else:
                        last = center_of(page, '#hand .card[data-card-id="%s"]' % action)
                        page.mouse.click(last[0], last[1])
                run.snaps[label] = state_of(page)
        except Exception as exc:  # 路径中途出错：记下来，交给各条检查报失败
            run.errors.append('路径 %s：%s: %s' % (name, type(exc).__name__, exc))


class QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map, **{'.js': 'text/javascript', '.css': 'text/css'})

    def log_message(self, *args):
        pass


def collect_runs():
    """用 file:// 与本地静态服务各打开一次，跑完八条路径。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return [], '未安装 Playwright：%s' % exc
    runs = []
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(REF_DIR)))
    except Exception as exc:
        return [], '本地静态服务启动失败：%s: %s' % (type(exc).__name__, exc)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        bases = [
            ('file', REF_DIR.as_uri() + '/'),
            ('http', 'http://127.0.0.1:%d/' % server.server_address[1]),
        ]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                for mode, base in bases:
                    context = browser.new_context(viewport={'width': VIEWPORT[0], 'height': VIEWPORT[1]})
                    page = context.new_page()
                    page.set_default_timeout(5000)
                    run = Run(mode, base)
                    page.on('request', lambda request, run=run: run.loads[-1].append(request.url))
                    page.on('console', lambda msg, run=run: run.console_errors.append(msg.text)
                            if msg.type == 'error' else None)
                    page.on('pageerror', lambda err, run=run: run.console_errors.append(str(err)))
                    play_paths(page, run)
                    runs.append(run)
                    context.close()
            finally:
                browser.close()
    except Exception as exc:  # 浏览器起不来或中途断掉：已跑完的记录照常交给各条检查
        return runs, '浏览器启动或运行失败：%s: %s' % (type(exc).__name__, exc)
    finally:
        server.shutdown()
        server.server_close()
    return runs, ''


def need_runs(runs, boot_error):
    if not runs:
        raise AssertionError(boot_error or '没有可用的浏览器运行')


def hand_ids(snapshot):
    return [card['id'] for card in snapshot['hand']]


# --------------------------------------------------------------------------
# 结构与运行检查 S1–S11（每条一个断言）
# --------------------------------------------------------------------------

def s1_files():
    missing = [p for p in REQUIRED_FILES if not (REPO_DIR / p).is_file()]
    missing_dirs = [d for d in FOUR_PARTS if not (REPO_DIR / d).is_dir()]
    extra = []
    for path in sorted(REPO_DIR.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(REPO_DIR)
        if IGNORED_PARTS & set(rel.parts) or rel.name in IGNORED_NAMES:
            continue
        if rel.as_posix() not in REQUIRED_FILES:
            extra.append(rel.as_posix())
    assert not missing and not missing_dirs and not extra, '缺少文件 %s；缺少目录 %s；清单以外的文件 %s' % (
        missing, missing_dirs, extra)
    return '合同清单 %d/%d 个文件齐全；四部分目录齐全；清单以外的文件 0 个' % (
        len(REQUIRED_FILES), len(REQUIRED_FILES))


def parse_rubric(text):
    groups = {}
    blocks = {}
    group = None
    cid = None
    for line in text.splitlines():
        head = re.match(r'^##\s+(视觉|功能|定量)\b', line)
        if head:
            group, cid = head.group(1), None
            continue
        head = re.match(r'^###\s+([VQF]\d+)\s+\S', line)
        if head:
            cid = head.group(1)
            groups[cid] = group
            blocks[cid] = {}
            continue
        field = re.match(r'^-\s*(对应需求|判定办法|是/否标准)：(.*)$', line)
        if field and cid:
            blocks[cid][field.group(1)] = field.group(2).strip()
    return groups, blocks


def s2_traceability():
    brief_rs = sorted(set(re.findall(r'^###\s+R([1-8])\s', read_text(BRIEF), re.M)))
    groups, blocks = parse_rubric(read_text(RUBRIC_MD))
    cited = {cid: re.findall(r'R([1-8])', block.get('对应需求', '')) for cid, block in blocks.items()}
    empty = sorted(cid for cid, rs in cited.items() if not rs)
    covered = sorted({r for rs in cited.values() for r in rs})
    dangling = sorted({r for r in covered if r not in brief_rs})
    assert (brief_rs == [str(i) for i in range(1, 9)] and not empty and not dangling
            and covered == brief_rs), (
        '需求原文 R 编号 %s；无对应需求的判据 %s；判据引用了不存在的 R %s；判据覆盖的 R %s'
        % (brief_rs, empty, dangling, covered))
    return '需求原文 R1–R8 共 8 条；%d 条判据逐条标明对应需求，合计覆盖 R1–R8，无悬空引用' % len(blocks)


def s3_rubric_shape():
    groups, blocks = parse_rubric(read_text(RUBRIC_MD))
    counts = {name: sum(1 for g in groups.values() if g == name) for name in ('视觉', '功能', '定量')}
    incomplete = sorted(cid for cid, block in blocks.items()
                        if not block.get('判定办法') or not block.get('是/否标准'))
    expected_ids = ['V1', 'V2', 'V3', 'F1', 'F2', 'F3', 'F4', 'F5', 'Q1', 'Q2', 'Q3']
    assert (counts == {'视觉': 3, '功能': 5, '定量': 3} and not incomplete
            and sorted(groups) == sorted(expected_ids)), (
        '分组条数 %s（应为 视觉 3 / 功能 5 / 定量 3）；缺判定办法或是/否标准的判据 %s；判据编号 %s'
        % (counts, incomplete, sorted(groups)))
    return '视觉 3 条、功能 5 条、定量 3 条；每条都写了判定办法与是/否标准'


def s4_licenses():
    listed = read_text(LICENSES)
    files = sorted(p.relative_to(TASK_DIR).as_posix()
                   for folder in ('02-inputs', '03-reference')
                   for p in (TASK_DIR / folder).rglob('*') if p.is_file())
    unlisted = [f for f in files if f not in listed]
    phrases = ['AI 模型训练与评测', '允许改写加工', '不转售', '不再分发', '牌名与数值取自']
    missing_phrases = [p for p in phrases if p not in listed]
    assert not unlisted and not missing_phrases, '未登记来源的文件 %s；授权说明缺少 %s' % (unlisted, missing_phrases)
    return ('02-inputs/ 与 03-reference/ 下 %d 个文件全部登记；写明牌名与数值取自需求原文；'
            '授权口径含训练与评测、允许改写加工、不转售、不再分发' % len(files))


def s5_topic():
    brief = read_text(BRIEF)
    section = re.search(r'^##\s+选题\s*$(.*?)(?=^##\s)', brief, re.M | re.S)
    title = re.search(r'<title>(.*?)</title>', read_text(REF_DIR / 'index.html'), re.S)
    words = ['卡牌对战', 'Visual Coding 网页游戏', '困难']
    in_brief = [w for w in words if not section or w not in section.group(1)]
    in_title = [w for w in words if not title or w not in title.group(1)]
    assert not in_brief and not in_title, '选题段缺少 %s；页面标题缺少 %s' % (in_brief, in_title)
    return '选题段与页面标题都含「卡牌对战」「Visual Coding 网页游戏」「困难」'


def s6_text_format():
    checked = 0
    bad = []
    for path in sorted(REPO_DIR.rglob('*')):
        if not path.is_file() or IGNORED_PARTS & set(path.relative_to(REPO_DIR).parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name != '.gitattributes':
            continue
        data = path.read_bytes()
        checked += 1
        problems = []
        if data.startswith(b'\xef\xbb\xbf'):
            problems.append('有 BOM')
        if b'\r' in data:
            problems.append('含 CR')
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            problems.append('不是 UTF-8')
        if problems:
            bad.append('%s：%s' % (path.relative_to(REPO_DIR).as_posix(), '、'.join(problems)))
    attrs = (REPO_DIR / '.gitattributes').read_text(encoding='utf-8') if (REPO_DIR / '.gitattributes').is_file() else ''
    attr_bad = []
    if '* text=auto eol=lf' not in attrs:
        attr_bad.append('缺 * text=auto eol=lf')
    if 'binary' not in attrs:
        attr_bad.append('没有 binary 标记')
    assert not bad and not attr_bad, '文本文件 %s；.gitattributes %s' % (bad, attr_bad)
    return '%d 个文本文件均为 UTF-8 无 BOM、LF 换行；.gitattributes 含 * text=auto eol=lf 与 binary 标记' % checked


def s7_generated_data():
    spec = importlib.util.spec_from_file_location('build_deck', str(BUILD_DECK))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cards_text = CARDS_CSV.read_bytes().decode('utf-8')
    foes_text = FOES_CSV.read_bytes().decode('utf-8')
    deck_text = DECK_JS.read_bytes().decode('utf-8')
    cards = module.parse_cards(module.read_csv(CARDS_CSV))
    foes = module.parse_foes(module.read_csv(FOES_CSV))
    mismatch = []
    if module.render_cards_csv() != cards_text:
        mismatch.append('cards.csv 与脚本内置牌表不一致')
    if module.render_foes_csv() != foes_text:
        mismatch.append('foes.csv 与脚本内置敌方表不一致')
    if module.render_deck_js(cards, foes) != deck_text:
        mismatch.append('deck_data.js 与脚本按两份 CSV 渲染出的文本不一致')
    assert not mismatch, '；'.join(mismatch)
    return 'cards.csv、foes.csv 可由 build_deck.py --emit-csv 逐字节重现；deck_data.js 与脚本按两份 CSV 渲染出的文本逐字节相同'


def s8_runtime(runs, boot_error):
    problems = []
    notes = []
    if not runs:
        problems.append(boot_error or '没有可用的浏览器运行')
    for run in runs:
        external = run.external_requests()
        notes.append('%s：console error %d 条，对外请求 %d 个' % (run.mode, len(run.console_errors), len(external)))
        if run.console_errors:
            problems.append('%s console error：%s' % (run.mode, run.console_errors[:3]))
        if external:
            problems.append('%s 对外请求：%s' % (run.mode, external[:3]))
        if run.errors:
            problems.append('%s 路径出错：%s' % (run.mode, run.errors[:2]))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def s9_self_made():
    head = '\n'.join(read_text(BRIEF).splitlines()[:8])
    assert '自拟委托，不是真实委托脱敏' in head, '需求原文开头没有写明「自拟委托，不是真实委托脱敏」'
    return '需求原文开头写明「自拟委托，不是真实委托脱敏」'


def s10_model(runs, boot_error, cards, foes):
    need_runs(runs, boot_error)
    problems = []
    steps = 0

    def differs(got, expect):
        return any(got[key] != expect[key] for key in expect) or set(got) != set(expect) | {'log'}

    for run in runs:
        for name, path in PATHS:
            model = DuelModel(cards, foes)
            if differs(run.snap(name + '.init'), model.snapshot()):
                problems.append('%s 路径 %s 开局与模型不一致' % (run.mode, name))
                continue
            for label, action in path:
                if action in MODEL_ACTIONS:
                    model.end_turn()
                elif action != 'probe' and action not in ('again', 'unlock'):
                    model.play(action)
                else:
                    continue
                steps += 1
                got = run.snap(label)
                expect = model.snapshot()
                if differs(got, expect):
                    keys = ('playerHp', 'foeHp', 'energy', 'shield', 'burn', 'vuln', 'turn', 'stage', 'status')
                    problems.append('%s 路径 %s 的 %s 与模型不一致（页面 %s，模型 %s）' % (
                        run.mode, name, label, {k: got[k] for k in keys}, {k: expect[k] for k in keys}))
                    break
    assert not problems, '；'.join(problems[:3])
    return '八条路径共 %d 步点击，页面快照与独立规则模型逐步一致' % steps


def _brief_section(text, title):
    match = re.search(r'^##\s+' + re.escape(title) + r'[^\n]*$(.*?)(?=^##\s)', text, re.M | re.S)
    return match.group(1) if match else ''


def _table_rows(block):
    rows = []
    for line in block.splitlines():
        line = line.strip()
        if not (line.startswith('|') and line.endswith('|')):
            continue
        cells = [c.strip().replace('\x00', '|') for c in line[1:-1].replace('\\|', '\x00').split('|')]
        rows.append(cells)
    return rows


def s11_brief_matches_data():
    brief = read_text(BRIEF)
    cards = read_cards()
    foes = read_foes()
    deck_cards, deck_foes = read_deck_js()
    problems = []

    card_rows = [r for r in _table_rows(_brief_section(brief, '牌表')) if len(r) == 5 and re.fullmatch(r'c\d{2}', r[0])]
    brief_cards = [{'id': r[0], 'name': r[1], 'cost': int(r[2]), 'kind': r[3], 'value': int(r[4])} for r in card_rows
                   if r[2].isdigit() and r[4].isdigit()]
    if brief_cards != cards:
        problems.append('需求原文牌表与 cards.csv 不一致')
    if brief_cards != deck_cards:
        problems.append('需求原文牌表与 deck_data.js 不一致')

    foe_rows = [r for r in _table_rows(_brief_section(brief, '敌方数值')) if len(r) == 4 and r[0] in ('1', '2', '3')]
    brief_foes = {int(r[0]): {'hp': int(r[2]), 'pattern': r[3]} for r in foe_rows if r[2].isdigit()}
    csv_foes = {stage: {'hp': f['hp'], 'pattern': pattern_text(f['pattern'])} for stage, f in foes.items()}
    deck_foes_text = {stage: {'hp': f['hp'], 'pattern': pattern_text(f['pattern'])} for stage, f in deck_foes.items()}
    if brief_foes != csv_foes:
        problems.append('需求原文敌方数值表与 foes.csv 不一致')
    if brief_foes != deck_foes_text:
        problems.append('需求原文敌方数值表与 deck_data.js 不一致')

    names = re.search(r"var FOE_NAMES = \{ 1: '([^']+)', 2: '([^']+)', 3: '([^']+)' \};", read_text(GAME_JS))
    if not names or [r[1] for r in foe_rows] != [names.group(1), names.group(2), names.group(3)]:
        problems.append('需求原文敌方数值表里的敌方名与 game.js 的 FOE_NAMES 不一致')

    parts = re.split(r'^###\s+R([1-8])\s', brief, flags=re.M)
    sections = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}
    missing = ['R%d「%s」' % (number, sentence) for number, sentences in sorted(R_SENTENCES.items())
               for sentence in sentences if sentence not in sections.get(number, '')]
    if missing:
        problems.append('需求原文 R 正文缺少关键句 %s' % missing)

    assert not problems, '；'.join(problems)
    return ('需求原文牌表 %d 行、敌方数值表 %d 行与 cards.csv、foes.csv、deck_data.js 逐项一致；'
            'R1–R8 正文 %d 句关键句在位' % (len(brief_cards), len(brief_foes),
                                     sum(len(v) for v in R_SENTENCES.values())))


# --------------------------------------------------------------------------
# 规则级断言 R1–R8（每条一个断言；期望值是手工推导的字面量）
# --------------------------------------------------------------------------

def r1_cards(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        init = run.snap('A.init')
        probe = run.probe('A1')
        face_ok = all([card[key] for card in probe['cards']] == want for key, want in R1_FACE.items())
        ok = (init['hand'] == R1_HAND and init['energy'] == 4 and face_ok
              and probe['deck'] == '8' and probe['discard'] == '0'
              and hand_ids(run.snap('E12')) == R1_IDS and hand_ids(run.snap('G13')) == R1_IDS)
        notes.append('%s：开局手牌 %s，牌面费用 %s、类型 %s、数值 %s，能量 %d，牌库 %s、弃牌 %s；换关后手牌 %s' % (
            run.mode, ' '.join(hand_ids(init)), ' '.join(card['cost'] for card in probe['cards']),
            ' '.join(c['kind'] for c in probe['cards']), ' '.join(c['value'] for c in probe['cards']),
            init['energy'], probe['deck'], probe['discard'], ' '.join(hand_ids(run.snap('E12')))))
        if not ok:
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r2_play(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        wrong = []
        for label, probe_label, numbers, ids, discard in R2_STEPS:
            snap = run.snap(label)
            got = (snap['energy'], snap['burn'], snap['shield'], snap['vuln'], snap['foeHp'])
            if got != numbers or hand_ids(snap) != ids or run.probe(probe_label)['discard'] != discard:
                wrong.append('%s 实测 %s %s 弃牌 %s' % (label, got, hand_ids(snap), run.probe(probe_label)['discard']))
        notes.append('%s：%d 个时刻的 energy/burn/shield/vuln/foeHp、手牌、弃牌读数全部等于期望值' % (run.mode, len(R2_STEPS)))
        if wrong:
            problems.append('%s：%s' % (run.mode, '；'.join(wrong)))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r3_shield(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        a4, a6 = run.snap('A4'), run.snap('A6')
        b12, b13, b15 = run.snap('B12'), run.snap('B13'), run.snap('B15')
        b14, b16 = run.probe('B14'), run.probe('B16')
        c9, c11 = run.probe('C9'), run.probe('C11')
        h20, h20p, h21, h22 = run.snap('H23'), run.probe('H23'), run.snap('H24'), run.probe('H25')
        checks = {
            '玩家护盾挡攻击': a4['shield'] == 3 and a6['playerHp'] == 23 and a6['shield'] == 0,
            '玩家护盾回合末清零': b12['shield'] == 4 and b13['shield'] == 0 and b13['playerHp'] == 15,
            '敌方护盾抵消攻击': b14['foeShield'] == '3' and b13['foeHp'] == 4 and b15['foeHp'] == 3 and b16['foeShield'] == '0',
            '敌方护盾下次行动清零': c9['foeShield'] == '3' and c11['foeShield'] == '0',
            '灼烧不经过敌方护盾': (h20p['foeShield'] == '4' and h20['burn'] == 1 and h20['foeHp'] == 21
                            and h21['foeHp'] == 20 and 'S2T3 灼烧结算：敌方生命 -1，灼烧 1→0' in h21['log']
                            and h22['foeShield'] == '0'),
        }
        notes.append('%s：%s' % (run.mode, '，'.join('%s %s' % (k, '成立' if v else '不成立') for k, v in checks.items())))
        if not all(checks.values()):
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r4_burn(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        a4, a6, a14, a16 = run.snap('A4'), run.snap('A6'), run.snap('A14'), run.snap('A16')
        g12, g13 = run.snap('G12'), run.snap('G13')
        checks = {
            '点完 c03': (a4['burn'], a4['foeHp']) == (3, 27),
            '第 1 回合末': (a6['foeHp'], a6['burn']) == (24, 2),
            '第 2 回合末': (a14['foeHp'], a14['burn'], a14['vuln']) == (14, 1, 1),
            '第 3 回合末': (a16['foeHp'], a16['burn']) == (13, 0),
            '灼烧在步骤 ① 打死过关': (g12['foeHp'], g12['burn'], g13['stage']) == (3, 3, 2),
        }
        notes.append('%s：%s' % (run.mode, '，'.join('%s %s' % (k, '成立' if v else '不成立') for k, v in checks.items())))
        if not all(checks.values()):
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r5_vuln(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        a9, a11, a14 = run.snap('A9'), run.snap('A11'), run.snap('A14')
        b9, b10 = run.snap('B9'), run.snap('B10')
        checks = {
            '叠到 2 层': a9['vuln'] == 2,
            '6 伤害加 2': a11['foeHp'] == 16,
            '回合末减 1': a14['vuln'] == 1,
            '3 伤害加 1': b9['foeHp'] == 10,
            '4 伤害加 1': b10['foeHp'] == 5,
        }
        notes.append('%s：%s' % (run.mode, '，'.join('%s %s' % (k, '成立' if v else '不成立') for k, v in checks.items())))
        if not all(checks.values()):
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r6_intent(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        wrong = []
        for turn in range(1, 10):
            label = 'C.init' if turn == 1 else 'C%d' % (2 * turn - 1)
            start, probe, after = run.snap(label), run.probe('C1' if turn == 1 else label), run.snap('C%d' % (2 * turn))
            kind, value, boosted = R6_INTENTS[turn - 1]
            want = {'type': kind, 'value': value, 'boosted': boosted}
            if (start['intent'] != want or probe['intentType'] != INTENT_LABEL[kind]
                    or probe['intentValue'] != str(value) or probe['intentBoost'] != boosted
                    or after['playerHp'] != R6_HP[turn - 1]):
                wrong.append('第 %d 回合' % turn)
            if turn in R6_SHIELD and run.probe('C%d' % (2 * turn + 1))['foeShield'] != R6_SHIELD[turn]:
                wrong.append('第 %d 回合敌方护盾' % turn)
        g12, g13 = run.snap('G12'), run.snap('G13')
        burn_kill = (g12['intent'] == R6_BURN_KILL_BEFORE and g12['foeHp'] == 3 and g12['burn'] == 3
                     and g13['stage'] == 2 and g13['intent'] == R6_BURN_KILL_AFTER and g13['playerHp'] == 23
                     and not any(line.startswith('S1T3 敌方行动') for line in g13['log']))
        no_double = run.snap('E12')['playerHp'] == 23 and run.snap('E13')['playerHp'] == 18
        notes.append('%s：九回合意图与行动逐回合符合期望 %s；灼烧打死时敌方不行动、蓄力不带入下一关 %s；第 2 关首回合只扣 5 %s' % (
            run.mode, '是' if not wrong else '否（%s）' % '、'.join(wrong), '成立' if burn_kill else '不成立',
            '成立' if no_double else '不成立'))
        if wrong or not burn_kill or not no_double:
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r7_draw(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        b4, b4p, b8, b8p = run.snap('B4'), run.probe('B4p'), run.snap('B8'), run.probe('B8p')
        b13, b14 = run.snap('B13'), run.probe('B14')
        c2, c2p = run.snap('C2'), run.probe('C2p')
        d, dp = run.snap('D.S2T3.end'), run.probe('D.S2T4.pre')
        checks = {
            '第 1 回合末': hand_ids(b4) == ['c04', 'c05', 'c06', 'c07'] and (b4p['deck'], b4p['discard']) == ('5', '3'),
            '第 2 回合末': hand_ids(b8) == ['c04', 'c08', 'c09', 'c10'] and (b8p['deck'], b8p['discard']) == ('2', '6'),
            '牌库抽空整堆洗回': (hand_ids(b13) == ['c04', 'c09', 'c12', 'c01'] and (b14['deck'], b14['discard']) == ('8', '0')
                           and b13['log'][-1] == R7_B13_LOG),
            '不出牌不补牌': hand_ids(c2) == R1_IDS and (c2p['deck'], c2p['discard']) == ('8', '0'),
            '抽牌中途洗回': (hand_ids(d) == ['c11', 'c12', 'c01', 'c03'] and (dp['deck'], dp['discard']) == ('8', '0')
                         and d['log'][-1] == R7_D_LOG),
        }
        notes.append('%s：%s' % (run.mode, '，'.join('%s %s' % (k, '成立' if v else '不成立') for k, v in checks.items())))
        if not all(checks.values()):
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def r8_stages(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        e11, e12, e13 = run.snap('E11'), run.snap('E12'), run.snap('E13')
        final, final_probe = run.snap('D.S3T5.end'), run.probe('D.S3T5.post')
        c18, c18p, c19, c20 = run.snap('C18'), run.probe('C18p'), run.snap('C19'), run.snap('C20')
        f11, f12, f13, f15 = run.snap('F11'), run.snap('F12'), run.snap('F13'), run.snap('F15')
        g13, g14, g15 = run.snap('G13'), run.snap('G14'), run.snap('G15')
        neutral = {'intentType': '—', 'intentValue': '—', 'intentBoost': False}
        checks = {
            '开局 foeHp 27': run.snap('A.init')['foeHp'] == 27,
            '出牌阶段过关并重置': (e11['stage'], e11['foeHp'], e11['playerHp']) == (1, 5, 23)
                          and all(e12[k] == v for k, v in R8_E12.items()) and hand_ids(e12) == R1_IDS,
            '下一关首回合只扣 5': e13['playerHp'] == 18,
            '三关全清': (final['status'], final['stage'], final['foeHp'], final['playerHp']) == ('won', 3, 0, 11),
            '判负': (c18['status'], c18['playerHp']) == ('lost', 0) and c18['log'][-2:] == R8_LOST_LOG
                   and c19 == c18 == c20,
            '结束态意图牌显示「—」': all(final_probe[k] == v for k, v in neutral.items())
                            and all(c18p[k] == v for k, v in neutral.items()),
            '手牌输入锁': f11 == f12 == f13 and run.locks.get('F12') == '1'
                      and (f15['energy'], f15['shield'], hand_ids(f15)) == (3, 3, ['c01', 'c02', 'c04']),
            '结束回合输入锁': g13 == g14 == g15 and run.locks.get('G14') == '1',
        }
        notes.append('%s：%s' % (run.mode, '，'.join('%s %s' % (k, '成立' if v else '不成立') for k, v in checks.items())))
        if not all(checks.values()):
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


# --------------------------------------------------------------------------
# 判据 V1–V3、F1–F5、Q1–Q3（每条一个断言）
# --------------------------------------------------------------------------

def inside(inner, outer, slack=0.5):
    return (inner[2] - inner[0] > 0 and inner[3] - inner[1] > 0
            and inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def v1_layout(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    viewport = [0, 0, VIEWPORT[0], VIEWPORT[1]]
    for run in runs:
        for label in ('A1', 'A5', 'A10'):
            probe = run.probe(label)
            state = run.snap(label)
            scroll_ok = probe['scrollWidth'] <= probe['clientWidth']
            boxes = {'牌桌': probe['table'], '意图牌': probe['intentCard'], '手牌区': probe['hand']}
            boxes.update({'手牌 %s' % c['id']: c['rect'] for c in probe['cards']})
            offscreen = [k for k, r in boxes.items() if not inside(r, viewport)]
            burn_ok = probe['burnLabel'] == str(state['burn'])
            vuln_ok = probe['vulnLabel'] == str(state['vuln'])
            label_ok = inside(probe['burnRect'], probe['foePanel']) and inside(probe['vulnRect'], probe['foePanel'])
            notes.append('%s %s：scrollWidth %d ≤ clientWidth %d，%d 个包围盒在视口内，灼烧标签「%s」/ burn %d，易伤标签「%s」/ vuln %d，标签在敌方面板内 %s' % (
                run.mode, label, probe['scrollWidth'], probe['clientWidth'], len(boxes) - len(offscreen),
                probe['burnLabel'], state['burn'], probe['vulnLabel'], state['vuln'], '是' if label_ok else '否'))
            if not (scroll_ok and not offscreen and burn_ok and vuln_ok and label_ok):
                problems.append('%s %s：横向滚动条 %s，出界 %s，灼烧标签 %s，易伤标签 %s，标签在面板内 %s' % (
                    run.mode, label, '无' if scroll_ok else '有', offscreen, burn_ok, vuln_ok, label_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def v2_css_cards(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        for label in ('A1', 'A5'):
            probe = run.probe(label)
            state = run.snap(label)
            face_ok = len(probe['cards']) == len(state['hand']) and all(
                dom['id'] == card['id'] and dom['cost'] == str(card['cost']) and dom['name'] == card['name']
                and dom['kind'] == KIND_LABEL[card['kind']] and dom['value'] == str(card['value'])
                for dom, card in zip(probe['cards'], state['hand']))
            bitmaps = run.bitmap_requests()
            notes.append('%s %s：位图元素 %d，位图背景 %d，位图请求 %d，%d 张牌面文本与快照一致 %s' % (
                run.mode, label, probe['media'], probe['bitmapBackgrounds'], len(bitmaps), len(probe['cards']),
                '是' if face_ok else '否'))
            if probe['media'] or probe['bitmapBackgrounds'] or bitmaps or not face_ok:
                problems.append('%s %s：位图元素 %d，位图背景 %d，位图请求 %s，牌面文本一致 %s' % (
                    run.mode, label, probe['media'], probe['bitmapBackgrounds'], bitmaps[:2], face_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def v3_readouts(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        for label in ('A1', 'A5', 'A7', 'A13'):
            probe = run.probe(label)
            state = run.snap(label)
            expect = {
                '能量': (probe['energy'], str(state['energy'])),
                '玩家生命': (probe['playerHp'], str(state['playerHp'])),
                '玩家护盾': (probe['playerShield'], str(state['shield'])),
                '敌方生命': (probe['foeHp'], str(state['foeHp'])),
                '关卡回合': (probe['stageTurn'], '第 %d 关 · 回合 %d' % (state['stage'], state['turn'])),
                '意图类型': (probe['intentType'], INTENT_LABEL[state['intent']['type']]),
                '意图数值': (probe['intentValue'], str(state['intent']['value'])),
                '蓄力标记': (probe['intentBoost'], state['intent']['boosted']),
            }
            wrong = [k for k, (got, want) in expect.items() if got != want]
            rects = [c['rect'] for c in probe['cards']]
            overlap = any(rects[i][0] < rects[j][2] and rects[j][0] < rects[i][2]
                          and rects[i][1] < rects[j][3] and rects[j][1] < rects[i][3]
                          for i in range(len(rects)) for j in range(i + 1, len(rects)))
            notes.append('%s %s：能量 %s、生命 %s/%s、护盾 %s、敌方生命 %s、%s、意图 %s %s、×2 标记 %s；手牌互不遮挡 %s' % (
                run.mode, label, probe['energy'], probe['playerHp'], probe['foeHp'], probe['playerShield'],
                probe['foeHp'], probe['stageTurn'], probe['intentType'], probe['intentValue'],
                '显示' if probe['intentBoost'] else '隐藏', '是' if not overlap else '否'))
            if wrong or overlap:
                problems.append('%s %s：读数不符 %s，手牌互相遮挡 %s' % (run.mode, label, wrong, overlap))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def f1_burn_and_shield(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        before = run.snap('A4')
        after = run.snap('A6')
        ok = (before['burn'] == 3 and after['foeHp'] == before['foeHp'] - 3 and after['burn'] == 2
              and before['shield'] > 0 and after['shield'] == 0)
        b12, b13 = run.snap('B12'), run.snap('B13')
        idle_ok = b12['shield'] == 4 and b13['shield'] == 0
        notes.append('%s：burn %d 时结束回合，foeHp %d→%d（-%d），burn→%d，shield %d→%d' % (
            run.mode, before['burn'], before['foeHp'], after['foeHp'], before['foeHp'] - after['foeHp'],
            after['burn'], before['shield'], after['shield']))
        notes.append('%s：敌方本回合不攻击时 shield %d→%d' % (run.mode, b12['shield'], b13['shield']))
        if not (ok and idle_ok):
            problems.append('；'.join(notes[-2:]))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def f2_deck_and_play(runs, boot_error, cards):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        init = run.snap('A.init')
        probe = run.probe('A1')
        hand_ok = init['hand'] == cards[:4] and init['energy'] == 4
        face_ok = all(dom['id'] == card['id'] and dom['cost'] == str(card['cost']) and dom['name'] == card['name']
                      for dom, card in zip(probe['cards'], cards[:4]))
        a2, a3, a4 = run.snap('A2'), run.snap('A3'), run.snap('A4')
        steps_ok = (a2['energy'] == 3 and a2['burn'] == 2 and a3['energy'] == 2 and a3['burn'] == 3
                    and a4['energy'] == 1 and a4['shield'] == 3)
        a11, a12 = run.snap('A11'), run.snap('A12')
        blocked_ok = a12 == a11
        notes.append('%s：开局手牌与 cards.csv 前 4 行一致 %s，牌面费用与牌名一致 %s；点 c01/c02/c03 后 energy 3/2/1、burn 2/3、shield 3；能量 0 时点 c04 前后快照相同 %s' % (
            run.mode, '是' if hand_ok else '否', '是' if face_ok else '否', '是' if blocked_ok else '否'))
        if not (hand_ok and face_ok and steps_ok and blocked_ok):
            problems.append('%s：手牌与 CSV 一致 %s，牌面一致 %s，出牌扣能量并即时结算 %s，能量不足不生效 %s' % (
                run.mode, hand_ok, face_ok, steps_ok, blocked_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def log_problem(line, following=''):
    """返回 None 表示这一行合格；否则返回不合格的原因。"""
    for name, pattern in LOG_TEMPLATES:
        match = pattern.match(line)
        if not match:
            continue
        g = match.groupdict()
        if name == '打出攻击牌' and int(g['a']) + int(g['h']) != int(g['value']) + int(g['vuln'] or 0):
            return '数字不自洽（护盾抵消 + 敌方生命减少 ≠ value + 易伤）'
        if name == '灼烧结算' and not (int(g['d']) == int(g['before']) and int(g['after']) == int(g['before']) - 1):
            return '数字不自洽（灼烧层数应减 1）'
        if name == '敌方攻击' and int(g['a']) + int(g['h']) != int(g['damage']) and not (
                following.endswith('玩家生命归零，失败') and int(g['a']) + int(g['h']) <= int(g['damage'])):
            return '数字不自洽（护盾抵消 + 玩家生命减少 ≠ 伤害）'
        if name == '敌方防御' and g['value'] != g['shield']:
            return '数字不自洽（防御数值与敌方护盾不相等）'
        if name == '护盾清零' and int(g['after']) != max(0, int(g['before']) - 1):
            return '数字不自洽（易伤层数应减 1）'
        return None
    return '不匹配任何日志模板'


def f3_log(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    total = 0
    turns = {
        'A6': ('A4', ['S1T1 结束回合',
                      'S1T1 灼烧结算：敌方生命 -3，灼烧 3→2',
                      'S1T1 敌方行动：攻击 4 → 护盾抵消 3，玩家生命 -1',
                      'S1T1 护盾清零：0→0；易伤 0→0',
                      'S1T1 补牌：抽到 裂纹标记、旧伤揭起、重锤贯击']),
        'A14': ('A13', ['S1T2 结束回合',
                        'S1T2 灼烧结算：敌方生命 -2，灼烧 2→1',
                        'S1T2 敌方行动：蓄力 4 → 下回合攻击伤害 ×2',
                        'S1T2 护盾清零：0→0；易伤 2→1',
                        'S1T2 补牌：抽到 铁钎突刺、泼油引火、侧身肘击']),
        'A16': ('A15', ['S1T3 结束回合',
                        'S1T3 灼烧结算：敌方生命 -1，灼烧 1→0',
                        'S1T3 敌方行动：攻击 8（蓄力翻倍） → 护盾抵消 0，玩家生命 -8',
                        'S1T3 护盾清零：0→0；易伤 1→0',
                        'S1T3 补牌：手牌已满，未抽牌']),
    }
    for run in runs:
        verdicts = {}
        for snap in run.snaps.values():
            log_lines = snap['log']
            for index, line in enumerate(log_lines):
                following = log_lines[index + 1] if index + 1 < len(log_lines) else ''
                verdicts.setdefault(line, set()).add(log_problem(line, following))
        total = max(total, len(verdicts))
        bad = ['%s（%s）' % (line, sorted(why for why in whys if why)[0])
               for line, whys in sorted(verdicts.items()) if None not in whys]
        if bad:
            problems.append('%s 有 %d 行日志不合格：%s' % (run.mode, len(bad), bad[:3]))
        for label, (before_label, expected) in turns.items():
            before = run.snap(before_label)['log']
            got = run.snap(label)['log'][len(before):]
            if got != expected:
                problems.append('%s %s 的结算日志应为 %s，实为 %s' % (run.mode, label, expected, got))
    assert not problems, '；'.join(problems)
    return ('两种方式下八条路径各 %d 行互不相同的日志全部逐字符合模板且数字自洽；'
            '路径 A 三个回合的结算日志逐字等于「结束回合 → 灼烧结算 → 敌方行动 → 护盾清零与易伤递减 → 补牌」' % total)


def f4_shield(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        a4, a6 = run.snap('A4'), run.snap('A6')
        player_ok = a4['shield'] == 3 and a6['playerHp'] == a4['playerHp'] - 1
        b13, b15 = run.snap('B13'), run.snap('B15')
        b14p, b16p = run.probe('B14'), run.probe('B16')
        foe_ok = (b14p['foeShield'] == '3' and b13['foeHp'] == run.snap('B12')['foeHp']
                  and b15['foeHp'] == b13['foeHp'] - 1 and b16p['foeShield'] == '0')
        c8, c10 = run.snap('C8'), run.snap('C10')
        c9p, c11p = run.probe('C9'), run.probe('C11')
        clear_ok = c9p['foeShield'] == '3' and c11p['foeShield'] == '0' and c10['foeHp'] == c8['foeHp']
        h20, h20p, h21, h22 = run.snap('H23'), run.probe('H23'), run.snap('H24'), run.probe('H25')
        burn_ok = (h20p['foeShield'] == '4' and h20['burn'] == 1 and h20['foeHp'] == 21 and h21['foeHp'] == 20
                   and 'S2T3 灼烧结算：敌方生命 -1，灼烧 1→0' in h21['log'] and h22['foeShield'] == '0')
        notes.append('%s：玩家护盾 3 挡敌方攻击 4，生命 %d→%d；敌方防御后护盾读数 %s，攻击 4 后 foeHp %d→%d、护盾读数 %s；不出攻击时护盾读数 %s→%s；灼烧 %d 层在敌方护盾 %s 时把 foeHp %d→%d' % (
            run.mode, a4['playerHp'], a6['playerHp'], b14p['foeShield'], b13['foeHp'], b15['foeHp'],
            b16p['foeShield'], c9p['foeShield'], c11p['foeShield'], h20['burn'], h20p['foeShield'],
            h20['foeHp'], h21['foeHp']))
        if not (player_ok and foe_ok and clear_ok and burn_ok):
            problems.append('%s：玩家护盾抵消 %s，敌方护盾抵消 %s，敌方护盾清零 %s，灼烧不经过敌方护盾 %s' % (
                run.mode, player_ok, foe_ok, clear_ok, burn_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def f5_draw(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        b4, b8, b13 = run.snap('B4'), run.snap('B8'), run.snap('B13')
        b13p = run.probe('B14')
        top_up_ok = hand_ids(b4) == ['c04', 'c05', 'c06', 'c07'] and hand_ids(b8) == ['c04', 'c08', 'c09', 'c10']
        reshuffle_ok = (hand_ids(b13) == ['c04', 'c09', 'c12', 'c01']
                        and b13['log'][-1].endswith('（牌库抽空，弃牌堆 9 张整堆放回牌库底）')
                        and b13p['deck'] == '8' and b13p['discard'] == '0')
        d25 = run.snap('D.S2T3.end')
        mid_ok = (hand_ids(d25) == ['c11', 'c12', 'c01', 'c03']
                  and d25['log'][-1].endswith('（牌库抽空，弃牌堆 10 张整堆放回牌库底）'))
        notes.append('%s：回合末手牌 %s → %s；牌库抽空后手牌 %s（%s）；抽牌中途洗回后手牌 %s（%s）' % (
            run.mode, ' '.join(hand_ids(b4)), ' '.join(hand_ids(b8)), ' '.join(hand_ids(b13)),
            b13['log'][-1].split('：')[-1], ' '.join(hand_ids(d25)), d25['log'][-1].split('：')[-1]))
        if not (top_up_ok and reshuffle_ok and mid_ok):
            problems.append('%s：补到 4 张 %s，整堆洗回 %s，抽牌中途洗回 %s' % (
                run.mode, top_up_ok, reshuffle_ok, mid_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def q1_vuln_and_charge(runs, boot_error):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        v, w = run.snap('A10'), run.snap('A11')
        x, y = run.snap('A14'), run.snap('A16')
        charge_value = run.probe('A7')['intentValue']
        ok = (v['vuln'] == 2 and w['foeHp'] == v['foeHp'] - 8 and x['playerHp'] == w['playerHp']
              and run.snap('A6')['intent']['type'] == 'charge' and charge_value == '4'
              and y['playerHp'] == x['playerHp'] - 2 * int(charge_value))
        notes.append('%s：vuln %d 时打出 6 伤害攻击牌，foeHp %d→%d（-%d）；蓄力回合生命 %d→%d，意图牌数值 %s，下一回合生命 %d→%d（-%d）' % (
            run.mode, v['vuln'], v['foeHp'], w['foeHp'], v['foeHp'] - w['foeHp'], w['playerHp'], x['playerHp'],
            charge_value, x['playerHp'], y['playerHp'], x['playerHp'] - y['playerHp']))
        if not ok:
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def q2_stages(runs, boot_error, foes):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    for run in runs:
        first4 = hand_ids(run.snap('A.init'))
        open_ok = run.snap('A.init')['foeHp'] == foes[1]['hp']
        e11, e12, e13 = run.snap('E11'), run.snap('E12'), run.snap('E13')
        reset_ok = (e11['stage'] == 1 and e11['foeHp'] > 0
                    and e12['stage'] == 2 and e12['turn'] == 1 and e12['foeHp'] == foes[2]['hp']
                    and e12['shield'] == 0 and e12['burn'] == 0 and e12['vuln'] == 0 and e12['energy'] == 4
                    and hand_ids(e12) == first4 and e12['playerHp'] == e11['playerHp']
                    and e12['intent'] == {'type': foes[2]['pattern'][0][0], 'value': foes[2]['pattern'][0][1],
                                          'boosted': False})
        charge_ok = e13['playerHp'] == e12['playerHp'] - foes[2]['pattern'][0][1]

        order = [run.snap('D.init')['stage']] + [run.snap(label)['stage'] for label, action in PATH_D]
        seen = [stage for i, stage in enumerate(order) if i == 0 or stage != order[i - 1]]
        d_reset = True
        for before_label, after_label in (('D.S1T3.c09', 'D.S1T3.end'), ('D.S2T5.c04', 'D.S2T5.end')):
            before, after = run.snap(before_label), run.snap(after_label)
            d_reset = d_reset and (
                after['stage'] == before['stage'] + 1 and after['turn'] == 1
                and after['foeHp'] == foes[after['stage']]['hp'] and after['shield'] == 0 and after['burn'] == 0
                and after['vuln'] == 0 and after['energy'] == 4
                and hand_ids(after) == first4 and after['playerHp'] == before['playerHp']
                and after['intent'] == {'type': foes[after['stage']]['pattern'][0][0],
                                        'value': foes[after['stage']]['pattern'][0][1], 'boosted': False})
        final = run.snap(PATH_D[-1][0])
        win_ok = seen == [1, 2, 3] and d_reset and final['status'] == 'won' and final['stage'] == 3 and final['foeHp'] == 0
        c18, c19, c20 = run.snap('C18'), run.snap('C19'), run.snap('C20')
        lose_ok = c18['status'] == 'lost' and c18['playerHp'] == 0 and c19 == c18 and c20 == c18
        notes.append('%s：开局 foeHp %d；换关后 stage %d、turn %d、foeHp %d、hand %s、生命不变 %d，下一关首回合只扣 %d；通关路径依次到第 %s 关，末态 %s/foeHp %d；认输路径末态 %s/playerHp %d，再点无变化 %s' % (
            run.mode, run.snap('A.init')['foeHp'], e12['stage'], e12['turn'], e12['foeHp'],
            ' '.join(hand_ids(e12)), e12['playerHp'], e12['playerHp'] - e13['playerHp'],
            '→'.join(str(s) for s in seen), final['status'], final['foeHp'], c18['status'], c18['playerHp'],
            '是' if c19 == c18 == c20 else '否'))
        if not (open_ok and reset_ok and charge_ok and win_ok and lose_ok):
            problems.append('%s：开局敌方生命 %s，换关重置 %s，蓄力不带入下一关 %s，三关通关 %s，判负 %s' % (
                run.mode, open_ok, reset_ok, charge_ok, win_ok, lose_ok))
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


def q3_intent(runs, boot_error, foes):
    need_runs(runs, boot_error)
    problems = []
    notes = []
    pattern = foes[1]['pattern']
    for run in runs:
        charged = False
        sequence = []
        action_ok = True
        for turn in range(1, 10):
            kind, value = pattern[(turn - 1) % len(pattern)]
            boosted = kind == 'attack' and charged
            label = 'C.init' if turn == 1 else 'C%d' % (2 * turn - 1)
            start, probe, after = run.snap(label), run.probe('C1' if turn == 1 else label), run.snap('C%d' % (2 * turn))
            want = {'type': kind, 'value': value, 'boosted': boosted}
            shown_ok = (probe['intentType'] == INTENT_LABEL[kind] and probe['intentValue'] == str(value)
                        and probe['intentBoost'] == boosted)
            if kind == 'attack':
                loss = start['playerHp'] + start['shield'] - after['playerHp']
                action_ok = action_ok and loss == min(value * (2 if boosted else 1), start['playerHp'] + start['shield'])
            elif kind == 'defend':
                action_ok = action_ok and after['foeHp'] == start['foeHp'] and run.probe('C%d' % (2 * turn + 1))['foeShield'] == str(value)
            else:
                action_ok = action_ok and after['playerHp'] == start['playerHp'] and after['shield'] == start['shield']
            if start['intent'] != want or not shown_ok:
                action_ok = False
            sequence.append('%s%d%s' % (INTENT_LABEL[kind], value, '×2' if boosted else ''))
            charged = kind == 'charge'
        notes.append('%s：九回合意图 %s；每回合行动与预告一致 %s' % (
            run.mode, '、'.join(sequence), '是' if action_ok else '否'))
        if not action_ok:
            problems.append(notes[-1])
    assert not problems, '；'.join(problems)
    return '；'.join(notes)


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

def main():
    try:
        cards = read_cards()
        foes = read_foes()
    except Exception as exc:
        cards, foes = [], {}
        print('读取两份 CSV 失败：%s: %s' % (type(exc).__name__, exc))
    runs, boot_error = collect_runs()

    checks = [
        ('S1', '目录与文件清单', lambda: s1_files()),
        ('S2', 'R1–R8 与判据双向覆盖', lambda: s2_traceability()),
        ('S3', 'rubric 分组与判定办法', lambda: s3_rubric_shape()),
        ('S4', '来源与授权登记', lambda: s4_licenses()),
        ('S5', '选题、题型、难度三处吻合', lambda: s5_topic()),
        ('S6', '文本编码与换行', lambda: s6_text_format()),
        ('S7', '生成脚本与数据一致', lambda: s7_generated_data()),
        ('S8', '两种打开方式无 console error、无对外请求', lambda: s8_runtime(runs, boot_error)),
        ('S9', '自拟委托声明', lambda: s9_self_made()),
        ('S10', '规则模型逐步复核', lambda: s10_model(runs, boot_error, cards, foes)),
        ('S11', '需求原文与数据一致', lambda: s11_brief_matches_data()),
        ('R1', '规则级断言 · 牌表与费用', lambda: r1_cards(runs, boot_error)),
        ('R2', '规则级断言 · 出牌扣能量与即时结算', lambda: r2_play(runs, boot_error)),
        ('R3', '规则级断言 · 护盾抵消与回合末清零', lambda: r3_shield(runs, boot_error)),
        ('R4', '规则级断言 · 灼烧结算', lambda: r4_burn(runs, boot_error)),
        ('R5', '规则级断言 · 易伤加成', lambda: r5_vuln(runs, boot_error)),
        ('R6', '规则级断言 · 敌方意图预告与行动', lambda: r6_intent(runs, boot_error)),
        ('R7', '规则级断言 · 补牌与洗回', lambda: r7_draw(runs, boot_error)),
        ('R8', '规则级断言 · 胜负与三关', lambda: r8_stages(runs, boot_error)),
        ('V1', '无横向滚动条、同屏可见与层数标签', lambda: v1_layout(runs, boot_error)),
        ('V2', '牌面 CSS 绘制、无位图', lambda: v2_css_cards(runs, boot_error)),
        ('V3', '读数可见且与快照一致', lambda: v3_readouts(runs, boot_error)),
        ('F1', '灼烧结算与护盾回合末归零', lambda: f1_burn_and_shield(runs, boot_error)),
        ('F2', '牌表、费用与出牌结算', lambda: f2_deck_and_play(runs, boot_error, cards)),
        ('F3', '回合末结算顺序与日志格式', lambda: f3_log(runs, boot_error)),
        ('F4', '护盾抵消', lambda: f4_shield(runs, boot_error)),
        ('F5', '补牌与洗回', lambda: f5_draw(runs, boot_error)),
        ('Q1', '易伤加成与蓄力翻倍', lambda: q1_vuln_and_charge(runs, boot_error)),
        ('Q2', '胜负与三关', lambda: q2_stages(runs, boot_error, foes)),
        ('Q3', '意图预告与行动一致', lambda: q3_intent(runs, boot_error, foes)),
    ]

    print('炉烬三关 · 自动判定（file:// 与 http:// 各跑一遍）')
    results = []
    asserted = 0
    for cid, title, check in checks:
        try:
            measured = check()
        except AssertionError as exc:
            asserted += 1
            results.append((cid, False))
            print('[%s] FAIL %s — %s' % (cid, title, exc))
        except Exception as exc:
            results.append((cid, False))
            print('[%s] FAIL %s — 检查执行出错：%s: %s' % (cid, title, type(exc).__name__, exc))
        else:
            asserted += 1
            results.append((cid, True))
            print('[%s] PASS %s — 实测：%s' % (cid, title, measured))

    def tally(prefix):
        picked = [ok for cid, ok in results if cid.startswith(prefix)]
        return sum(picked), len(picked)

    structural, rule, criteria = tally('S'), tally('R'), tally(('V', 'F', 'Q'))
    failed = [cid for cid, ok in results if not ok]
    print('== 汇总：结构与运行检查 %d/%d 通过；规则级断言 %d/%d 通过；判据 %d/%d 通过；断言 %d 次，失败 %d ==' % (
        structural[0], structural[1], rule[0], rule[1], criteria[0], criteria[1], asserted, len(failed)))
    if failed:
        print('未通过：%s' % '、'.join(failed))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
