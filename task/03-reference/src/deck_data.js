/* 由 task/tools/build_deck.py 生成，请勿手改。
 * 源数据：task/02-inputs/cards.csv、task/02-inputs/foes.csv
 */
(function (root) {
  'use strict';
  root.DUEL_DATA = {
    cards: [
      { "id": "c01", "name": "余烬撒播", "cost": 1, "kind": "burn", "value": 2 },
      { "id": "c02", "name": "火星引线", "cost": 1, "kind": "burn", "value": 1 },
      { "id": "c03", "name": "陶土垒壁", "cost": 1, "kind": "shield", "value": 3 },
      { "id": "c04", "name": "短槌敲击", "cost": 1, "kind": "attack", "value": 4 },
      { "id": "c05", "name": "裂纹标记", "cost": 1, "kind": "vuln", "value": 1 },
      { "id": "c06", "name": "旧伤揭起", "cost": 1, "kind": "vuln", "value": 1 },
      { "id": "c07", "name": "重锤贯击", "cost": 2, "kind": "attack", "value": 6 },
      { "id": "c08", "name": "铁钎突刺", "cost": 1, "kind": "attack", "value": 3 },
      { "id": "c09", "name": "泼油引火", "cost": 1, "kind": "burn", "value": 2 },
      { "id": "c10", "name": "侧身肘击", "cost": 1, "kind": "attack", "value": 4 },
      { "id": "c11", "name": "铁板横挡", "cost": 1, "kind": "shield", "value": 4 },
      { "id": "c12", "name": "落锤砸击", "cost": 2, "kind": "attack", "value": 5 }
    ],
    foes: [
      { "stage": 1, "hp": 27, "pattern": [{ "type": "attack", "value": 4 }, { "type": "charge", "value": 4 }, { "type": "attack", "value": 4 }, { "type": "defend", "value": 3 }, { "type": "attack", "value": 3 }, { "type": "defend", "value": 4 }] },
      { "stage": 2, "hp": 36, "pattern": [{ "type": "attack", "value": 5 }, { "type": "defend", "value": 4 }, { "type": "charge", "value": 4 }, { "type": "attack", "value": 4 }, { "type": "attack", "value": 4 }, { "type": "defend", "value": 5 }] },
      { "stage": 3, "hp": 44, "pattern": [{ "type": "attack", "value": 5 }, { "type": "attack", "value": 4 }, { "type": "charge", "value": 5 }, { "type": "attack", "value": 5 }, { "type": "defend", "value": 5 }, { "type": "attack", "value": 4 }] }
    ]
  };
})(window);
