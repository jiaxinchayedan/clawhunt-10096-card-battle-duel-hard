/* 炉烬三关 —— 对局逻辑与渲染。
 * 经典脚本、零依赖：双击 index.html 或走静态站点都能开局。
 * 规则见 task/01-brief/需求原文.md 的 R1–R8；数据来自 src/deck_data.js（由 tools/build_deck.py 生成）。 */
(function () {
  'use strict';

  var DATA = window.DUEL_DATA;
  var RULES = { playerHp: 24, energy: 4, handSize: 4, stages: 3 };
  var FOE_NAMES = { 1: '锈壳斥候', 2: '覆霜司炉', 3: '焦岩巨像' };
  var KIND_LABEL = { attack: '攻击', shield: '护盾', burn: '灼烧', vuln: '易伤' };
  var INTENT_LABEL = { attack: '攻击', defend: '防御', charge: '蓄力' };
  var STATUS_TEXT = { playing: '对局进行中', won: '三关全清，胜利', lost: '玩家生命归零，失败' };
  var LOCK_MS = 300;

  /* 内部状态比快照多四项：foeShield（敌方护盾）、charged（蓄力标记）、deck、discard。 */
  var G = null;
  var lockUntil = 0;
  var lockTimer = null;

  function $(id) { return document.getElementById(id); }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }

  function foeOf(stage) {
    for (var i = 0; i < DATA.foes.length; i++) {
      if (DATA.foes[i].stage === stage) { return DATA.foes[i]; }
    }
    throw new Error('缺少第 ' + stage + ' 关的敌方数据');
  }

  function copyCard(card) {
    return { id: card.id, name: card.name, cost: card.cost, kind: card.kind, value: card.value };
  }

  function log(text) {
    G.log.push('S' + G.stage + 'T' + G.turn + ' ' + text);
  }

  /* 换关后的短输入锁：过关那一下的连点不落到新关卡上。锁内点击手牌与「结束回合」都不生效。 */
  function lockInput() {
    lockUntil = Date.now() + LOCK_MS;
    document.body.setAttribute('data-locked', '1');
    if (lockTimer) { clearTimeout(lockTimer); }
    lockTimer = setTimeout(function () { document.body.setAttribute('data-locked', '0'); }, LOCK_MS);
  }

  function inputLocked() { return Date.now() < lockUntil; }

  function intentFor(stage, turn) {
    var pattern = foeOf(stage).pattern;
    var item = pattern[(turn - 1) % pattern.length];
    return { type: item.type, value: item.value, boosted: item.type === 'attack' && G.charged };
  }

  /* 补牌：从牌库顶逐张抽到手牌满 4 张；牌库抽空时把弃牌堆整堆（保持原顺序）放到牌库底再继续抽。 */
  function refill() {
    var drawn = [];
    var returned = 0;
    while (G.hand.length < RULES.handSize) {
      if (G.deck.length === 0) {
        if (G.discard.length === 0) { break; }
        returned = G.discard.length;
        G.deck = G.deck.concat(G.discard);
        G.discard = [];
      }
      var card = G.deck.shift();
      G.hand.push(card);
      drawn.push(card);
    }
    return { drawn: drawn, returned: returned };
  }

  function enterStage(stage) {
    G.stage = stage;
    G.turn = 1;
    G.foeHp = foeOf(stage).hp;
    G.shield = 0;
    G.burn = 0;
    G.vuln = 0;
    G.foeShield = 0;
    G.charged = false;
    G.energy = RULES.energy;
    G.deck = DATA.cards.map(copyCard);
    G.discard = [];
    G.hand = [];
    refill();
    G.intent = intentFor(stage, G.turn);
  }

  function startGame() {
    G = { playerHp: RULES.playerHp, status: 'playing', log: [] };
    enterStage(1);
    publish();
    render();
  }

  /* 只读快照：字段恰好是合同列的 12 项，每步结算后整体替换。 */
  function publish() {
    window.__DUEL_STATE__ = {
      playerHp: G.playerHp,
      foeHp: G.foeHp,
      energy: G.energy,
      hand: G.hand.map(copyCard),
      shield: G.shield,
      burn: G.burn,
      vuln: G.vuln,
      intent: { type: G.intent.type, value: G.intent.value, boosted: G.intent.boosted },
      turn: G.turn,
      stage: G.stage,
      status: G.status,
      log: G.log.slice()
    };
  }

  function stageCleared() {
    G.foeHp = 0;
    log('敌方生命归零，过关');
    if (G.stage >= RULES.stages) {
      G.status = 'won';
      log('三关全清，胜利');
      return;
    }
    var next = G.stage + 1;
    enterStage(next);
    lockInput();
    log('进入第 ' + next + ' 关：护盾、灼烧、易伤、敌方护盾与蓄力清零，能量回到 ' + RULES.energy +
      '，牌库恢复初始牌序并重新发 ' + RULES.handSize + ' 张');
  }

  function play(cardId) {
    if (G.status !== 'playing' || inputLocked()) { return; }
    var index = -1;
    for (var i = 0; i < G.hand.length; i++) {
      if (G.hand[i].id === cardId) { index = i; break; }
    }
    if (index < 0) { return; }
    var card = G.hand[index];
    if (card.cost > G.energy) { return; }
    G.energy -= card.cost;
    G.hand.splice(index, 1);
    G.discard.push(card);
    var head = '打出 ' + card.name + '（费用 ' + card.cost + '）：';
    if (card.kind === 'attack') {
      var damage = card.value + G.vuln;
      var absorbed = Math.min(G.foeShield, damage);
      var loss = damage - absorbed;
      G.foeShield -= absorbed;
      G.foeHp -= loss;
      log(head + '攻击 ' + card.value + (G.vuln > 0 ? '+易伤 ' + G.vuln : '') +
        ' → 敌方护盾抵消 ' + absorbed + '，敌方生命 -' + loss);
    } else if (card.kind === 'shield') {
      G.shield += card.value;
      log(head + '护盾 +' + card.value + '，当前 ' + G.shield);
    } else if (card.kind === 'burn') {
      G.burn += card.value;
      log(head + '灼烧 +' + card.value + '，当前 ' + G.burn);
    } else if (card.kind === 'vuln') {
      G.vuln += card.value;
      log(head + '易伤 +' + card.value + '，当前 ' + G.vuln);
    }
    if (G.foeHp <= 0) { stageCleared(); }
    publish();
    render();
  }

  function endTurn() {
    if (G.status !== 'playing' || inputLocked()) { return; }
    log('结束回合');

    /* ① 敌方灼烧扣血并减 1 层（不经过敌方护盾）；敌方生命归零就在这里过关，敌方不再行动。 */
    if (G.burn > 0) {
      var burnDamage = G.burn;
      G.foeHp -= burnDamage;
      G.burn -= 1;
      log('灼烧结算：敌方生命 -' + burnDamage + '，灼烧 ' + burnDamage + '→' + G.burn);
      if (G.foeHp <= 0) {
        stageCleared();
        publish();
        render();
        return;
      }
    }

    /* ② 敌方按预告意图行动；行动开始时先清掉上一回合留下的敌方护盾。 */
    G.foeShield = 0;
    var intent = G.intent;
    if (intent.type === 'attack') {
      var damage = intent.value * (G.charged ? 2 : 1);
      var absorbed = Math.min(G.shield, damage);
      var loss = Math.min(damage - absorbed, G.playerHp);
      G.shield -= absorbed;
      G.playerHp -= loss;
      log('敌方行动：攻击 ' + damage + (G.charged ? '（蓄力翻倍）' : '') +
        ' → 护盾抵消 ' + absorbed + '，玩家生命 -' + loss);
      G.charged = false;
    } else if (intent.type === 'defend') {
      G.foeShield = intent.value;
      log('敌方行动：防御 ' + intent.value + ' → 敌方护盾 ' + G.foeShield);
      G.charged = false;
    } else {
      G.charged = true;
      log('敌方行动：蓄力 ' + intent.value + ' → 下回合攻击伤害 ×2');
    }
    if (G.playerHp <= 0) {
      G.playerHp = 0;
      G.status = 'lost';
      log('玩家生命归零，失败');
      publish();
      render();
      return;
    }

    /* ③ 护盾清零、易伤层数减 1（灼烧只在 ① 减层，这里不重复减）。 */
    var shieldBefore = G.shield;
    var vulnBefore = G.vuln;
    G.shield = 0;
    G.vuln = Math.max(0, G.vuln - 1);
    log('护盾清零：' + shieldBefore + '→0；易伤 ' + vulnBefore + '→' + G.vuln);

    /* ④ 能量回到 4，补牌到 4 张，进入下一回合。 */
    G.energy = RULES.energy;
    var got = refill();
    var text = got.drawn.length
      ? '补牌：抽到 ' + got.drawn.map(function (c) { return c.name; }).join('、')
      : '补牌：手牌已满，未抽牌';
    if (got.returned > 0) {
      text += '（牌库抽空，弃牌堆 ' + got.returned + ' 张整堆放回牌库底）';
    }
    log(text);
    G.turn += 1;
    G.intent = intentFor(G.stage, G.turn);
    publish();
    render();
  }

  function effectText(card) {
    if (card.kind === 'attack') {
      return '造成 ' + card.value + ' 伤害' + (G.vuln > 0 ? '，易伤 +' + G.vuln : '');
    }
    if (card.kind === 'shield') { return '获得 ' + card.value + ' 点护盾'; }
    if (card.kind === 'burn') { return '敌方灼烧 +' + card.value + ' 层'; }
    return '敌方易伤 +' + card.value + ' 层';
  }

  function makeCard(card) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'card card-' + card.kind;
    button.setAttribute('data-card-id', card.id);
    if (G.status !== 'playing' || card.cost > G.energy) {
      button.className += ' unplayable';
      button.setAttribute('aria-disabled', 'true');
    }
    button.appendChild(el('span', 'card-cost', String(card.cost)));
    button.appendChild(el('span', 'card-name', card.name));
    var art = el('span', 'card-art', '');
    art.appendChild(document.createElement('i'));
    button.appendChild(art);
    var foot = el('span', 'card-foot', '');
    foot.appendChild(el('span', 'card-value', String(card.value)));
    foot.appendChild(el('span', 'card-kind', KIND_LABEL[card.kind]));
    button.appendChild(foot);
    button.appendChild(el('span', 'card-effect', effectText(card)));
    return button;
  }

  function intentNote(intent) {
    if (intent.type === 'attack') {
      return intent.boosted
        ? '蓄力中：本回合实际伤害 ' + intent.value * 2
        : '回合结束时攻击你，造成 ' + intent.value + ' 点伤害';
    }
    if (intent.type === 'defend') { return '回合结束时获得 ' + intent.value + ' 点护盾，抵消你的攻击'; }
    return '回合结束时蓄力，下回合攻击伤害翻倍';
  }

  function setCount(id, value) {
    var node = $(id);
    node.textContent = String(value);
    node.parentNode.classList.toggle('is-on', value > 0);
    node.parentNode.classList.toggle('is-zero', value === 0);
  }

  function logClass(text) {
    if (text.indexOf('三关全清') >= 0) { return 'log-win'; }
    if (text.indexOf('玩家生命归零') >= 0) { return 'log-lose'; }
    if (text.indexOf(' 结束回合') >= 0) { return 'log-end'; }
    if (text.indexOf(' 敌方行动：') >= 0) { return 'log-foe'; }
    return '';
  }

  function render() {
    var foe = foeOf(G.stage);

    $('stage-turn').textContent = '第 ' + G.stage + ' 关 · 回合 ' + G.turn;
    var status = $('status-line');
    status.textContent = STATUS_TEXT[G.status];
    status.className = 'status-' + G.status;

    $('player-hp').textContent = String(G.playerHp);
    $('player-hp-bar').style.width = Math.max(0, G.playerHp) / RULES.playerHp * 100 + '%';
    setCount('player-shield', G.shield);
    $('energy-now').textContent = String(G.energy);
    var pips = $('energy-pips').children;
    for (var i = 0; i < pips.length; i++) { pips[i].className = i < G.energy ? 'on' : ''; }

    $('foe-name').textContent = FOE_NAMES[G.stage];
    $('foe-art').className = 'foe-art foe-' + G.stage;
    $('foe-hp').textContent = String(G.foeHp);
    $('foe-max-hp').textContent = String(foe.hp);
    $('foe-hp-bar').style.width = Math.max(0, G.foeHp) / foe.hp * 100 + '%';
    setCount('foe-shield-count', G.foeShield);
    setCount('foe-burn-count', G.burn);
    setCount('foe-vuln-count', G.vuln);

    var intentCard = $('intent-card');
    if (G.status === 'playing') {
      intentCard.className = 'intent-card intent-' + G.intent.type;
      $('intent-type').textContent = INTENT_LABEL[G.intent.type];
      $('intent-value').textContent = String(G.intent.value);
      $('intent-boost').hidden = !G.intent.boosted;
      $('intent-note').textContent = intentNote(G.intent);
    } else {
      intentCard.className = 'intent-card intent-none';
      $('intent-type').textContent = '—';
      $('intent-value').textContent = '—';
      $('intent-boost').hidden = true;
      $('intent-note').textContent = '对局已结束';
    }

    var hand = $('hand');
    hand.textContent = '';
    G.hand.forEach(function (card) { hand.appendChild(makeCard(card)); });

    $('deck-count').textContent = String(G.deck.length);
    $('discard-count').textContent = String(G.discard.length);
    $('end-turn').disabled = G.status !== 'playing';

    var list = $('log');
    list.textContent = '';
    G.log.forEach(function (line) {
      var item = document.createElement('li');
      item.className = logClass(line);
      item.textContent = line;
      list.appendChild(item);
    });
    list.scrollTop = list.scrollHeight;
  }

  function init() {
    document.body.setAttribute('data-locked', '0');
    $('hand').addEventListener('click', function (event) {
      var node = event.target;
      while (node && node !== this) {
        if (node.classList && node.classList.contains('card')) {
          play(node.getAttribute('data-card-id'));
          return;
        }
        node = node.parentNode;
      }
    });
    $('end-turn').addEventListener('click', endTurn);
    startGame();
  }

  init();
})();
