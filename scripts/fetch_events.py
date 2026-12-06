#!/usr/bin/env python3
"""
Fetch upcoming real-world volunteer events and ongoing local volunteer
opportunities in Japan from 7 public, robots.txt-compliant sources and write
normalized JSON to dist/data/events.json.

Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import html
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

JST = dt.timezone(dt.timedelta(hours=9))
USER_AGENT = "Mozilla/5.0 (compatible; VolunteerRadarBot/1.0; +https://volunteer.hisator-notebook.com/)"

# ---------------------------------------------------------------------------
# All 47 Japanese prefectures: (short, full, slug, lat, lng)
# ---------------------------------------------------------------------------
PREFECTURES: list[tuple[str, str, str, float, float]] = [
    ("北海道", "北海道", "hokkaido", 43.0686, 141.3508),
    ("青森", "青森県", "aomori", 40.8244, 140.7400),
    ("岩手", "岩手県", "iwate", 39.7020, 141.1545),
    ("宮城", "宮城県", "miyagi", 38.2601, 140.8824),
    ("秋田", "秋田県", "akita", 39.7186, 140.1024),
    ("山形", "山形県", "yamagata", 38.2486, 140.3275),
    ("福島", "福島県", "fukushima", 37.7542, 140.4592),
    ("茨城", "茨城県", "ibaraki", 36.3708, 140.4760),
    ("栃木", "栃木県", "tochigi", 36.5590, 139.8984),
    ("群馬", "群馬県", "gunma", 36.3229, 139.0129),
    ("埼玉", "埼玉県", "saitama", 35.9063, 139.6240),
    ("千葉", "千葉県", "chiba", 35.6131, 140.1134),
    ("東京", "東京都", "tokyo", 35.6812, 139.7671),
    ("神奈川", "神奈川県", "kanagawa", 35.4658, 139.6223),
    ("新潟", "新潟県", "niigata", 37.9122, 139.0616),
    ("富山", "富山県", "toyama", 36.7016, 137.2133),
    ("石川", "石川県", "ishikawa", 36.5781, 136.6480),
    ("福井", "福井県", "fukui", 36.0619, 136.2235),
    ("山梨", "山梨県", "yamanashi", 35.6672, 138.5689),
    ("長野", "長野県", "nagano", 36.6431, 138.1887),
    ("岐阜", "岐阜県", "gifu", 35.4095, 136.7566),
    ("静岡", "静岡県", "shizuoka", 34.9717, 138.3891),
    ("愛知", "愛知県", "aichi", 35.1709, 136.8815),
    ("三重", "三重県", "mie", 34.7341, 136.5105),
    ("滋賀", "滋賀県", "shiga", 35.0226, 135.9612),
    ("京都", "京都府", "kyoto", 35.0037, 135.7595),
    ("大阪", "大阪府", "osaka", 34.7025, 135.4959),
    ("兵庫", "兵庫県", "hyogo", 34.6933, 135.1955),
    ("奈良", "奈良県", "nara", 34.6808, 135.8194),
    ("和歌山", "和歌山県", "wakayama", 34.2323, 135.1917),
    ("鳥取", "鳥取県", "tottori", 35.4938, 134.2260),
    ("島根", "島根県", "shimane", 35.4641, 133.0637),
    ("岡山", "岡山県", "okayama", 34.6665, 133.9185),
    ("広島", "広島県", "hiroshima", 34.3946, 132.4573),
    ("山口", "山口県", "yamaguchi", 34.1731, 131.4807),
    ("徳島", "徳島県", "tokushima", 34.0746, 134.5514),
    ("香川", "香川県", "kagawa", 34.3507, 134.0466),
    ("愛媛", "愛媛県", "ehime", 33.8400, 132.7515),
    ("高知", "高知県", "kochi", 33.5670, 133.5435),
    ("福岡", "福岡県", "fukuoka", 33.5902, 130.4017),
    ("佐賀", "佐賀県", "saga", 33.2643, 130.2974),
    ("長崎", "長崎県", "nagasaki", 32.7525, 129.8705),
    ("熊本", "熊本県", "kumamoto", 32.8025, 130.7079),
    ("大分", "大分県", "oita", 33.2327, 131.6067),
    ("宮崎", "宮崎県", "miyazaki", 31.9158, 131.4317),
    ("鹿児島", "鹿児島県", "kagoshima", 31.5838, 130.5416),
    ("沖縄", "沖縄県", "okinawa", 26.2145, 127.6792),
]

PREF_BY_SHORT = {p[0]: p for p in PREFECTURES}
PREF_BY_FULL = {p[1]: p for p in PREFECTURES}
PREF_BY_SLUG = {p[2]: p for p in PREFECTURES}

# ---------------------------------------------------------------------------
# Major cities, wards, stations & districts: (keyword, pref_short, label, lat, lng)
# ---------------------------------------------------------------------------
PLACES: list[tuple[str, str, str, float, float]] = [
    # Tokyo
    ("西新宿", "東京", "新宿", 35.6905, 139.6948),
    ("歌舞伎町", "東京", "新宿", 35.6940, 139.7034),
    ("新宿", "東京", "新宿", 35.6909, 139.7003),
    ("道玄坂", "東京", "渋谷", 35.6584, 139.6968),
    ("宇田川", "東京", "渋谷", 35.6619, 139.6986),
    ("渋谷", "東京", "渋谷", 35.6580, 139.7016),
    ("神南", "東京", "渋谷", 35.6632, 139.7000),
    ("東池袋", "東京", "池袋", 35.7294, 139.7185),
    ("西池袋", "東京", "池袋", 35.7305, 139.7072),
    ("池袋", "東京", "池袋", 35.7295, 139.7109),
    ("銀座", "東京", "銀座", 35.6717, 139.7650),
    ("有楽町", "東京", "有楽町", 35.6749, 139.7629),
    ("日比谷", "東京", "有楽町", 35.6742, 139.7595),
    ("八重洲", "東京", "東京駅", 35.6808, 139.7706),
    ("丸の内", "東京", "東京駅", 35.6814, 139.7647),
    ("大手町", "東京", "大手町", 35.6867, 139.7660),
    ("日本橋", "東京", "日本橋", 35.6825, 139.7745),
    ("京橋", "東京", "京橋", 35.6769, 139.7701),
    ("恵比寿", "東京", "恵比寿", 35.6467, 139.7101),
    ("代官山", "東京", "代官山", 35.6481, 139.7031),
    ("中目黒", "東京", "中目黒", 35.6443, 139.6991),
    ("目黒", "東京", "目黒", 35.6339, 139.7158),
    ("表参道", "東京", "表参道", 35.6652, 139.7125),
    ("原宿", "東京", "原宿", 35.6702, 139.7027),
    ("青山", "東京", "青山", 35.6728, 139.7242),
    ("六本木", "東京", "六本木", 35.6628, 139.7314),
    ("麻布十番", "東京", "麻布十番", 35.6547, 139.7367),
    ("麻布", "東京", "麻布", 35.6565, 139.7350),
    ("赤坂", "東京", "赤坂", 35.6723, 139.7363),
    ("新橋", "東京", "新橋", 35.6664, 139.7583),
    ("汐留", "東京", "汐留", 35.6632, 139.7604),
    ("浜松町", "東京", "浜松町", 35.6556, 139.7571),
    ("田町", "東京", "田町", 35.6457, 139.7476),
    ("品川", "東京", "品川", 35.6285, 139.7388),
    ("五反田", "東京", "五反田", 35.6264, 139.7234),
    ("大崎", "東京", "大崎", 35.6197, 139.7286),
    ("大井町", "東京", "大井町", 35.6061, 139.7349),
    ("蒲田", "東京", "蒲田", 35.5625, 139.7161),
    ("大森", "東京", "大森", 35.5885, 139.7279),
    ("上野", "東京", "上野", 35.7141, 139.7774),
    ("御徒町", "東京", "上野", 35.7074, 139.7747),
    ("秋葉原", "東京", "秋葉原", 35.6984, 139.7731),
    ("神田", "東京", "神田", 35.6917, 139.7709),
    ("御茶ノ水", "東京", "御茶ノ水", 35.6998, 139.7652),
    ("水道橋", "東京", "水道橋", 35.7021, 139.7536),
    ("飯田橋", "東京", "飯田橋", 35.7021, 139.7449),
    ("神楽坂", "東京", "神楽坂", 35.7037, 139.7385),
    ("四谷", "東京", "四谷", 35.6860, 139.7302),
    ("四ツ谷", "東京", "四谷", 35.6860, 139.7302),
    ("市ヶ谷", "東京", "市ヶ谷", 35.6912, 139.7357),
    ("新大久保", "東京", "新大久保", 35.7013, 139.7000),
    ("高田馬場", "東京", "高田馬場", 35.7123, 139.7038),
    ("早稲田", "東京", "早稲田", 35.7058, 139.7192),
    ("大塚", "東京", "大塚", 35.7314, 139.7286),
    ("巣鴨", "東京", "巣鴨", 35.7335, 139.7393),
    ("王子", "東京", "王子", 35.7524, 139.7383),
    ("赤羽", "東京", "赤羽", 35.7777, 139.7210),
    ("浅草", "東京", "浅草", 35.7120, 139.7982),
    ("押上", "東京", "押上", 35.7107, 139.8133),
    ("錦糸町", "東京", "錦糸町", 35.6968, 139.8144),
    ("両国", "東京", "両国", 35.6958, 139.7931),
    ("門前仲町", "東京", "門前仲町", 35.6720, 139.7957),
    ("豊洲", "東京", "豊洲", 35.6550, 139.7962),
    ("お台場", "東京", "お台場", 35.6267, 139.7768),
    ("青海", "東京", "お台場", 35.6248, 139.7810),
    ("北千住", "東京", "北千住", 35.7497, 139.8049),
    ("自由が丘", "東京", "自由が丘", 35.6073, 139.6686),
    ("二子玉川", "東京", "二子玉川", 35.6115, 139.6268),
    ("三軒茶屋", "東京", "三軒茶屋", 35.6436, 139.6713),
    ("下北沢", "東京", "下北沢", 35.6613, 139.6680),
    ("用賀", "東京", "世田谷", 35.6265, 139.6345),
    ("成城", "東京", "世田谷", 35.6401, 139.5993),
    ("烏山", "東京", "世田谷", 35.6682, 139.6009),
    ("経堂", "東京", "世田谷", 35.6512, 139.6365),
    ("世田谷", "東京", "世田谷", 35.6466, 139.6532),
    ("中野", "東京", "中野", 35.7058, 139.6658),
    ("高円寺", "東京", "高円寺", 35.7053, 139.6497),
    ("阿佐ヶ谷", "東京", "阿佐ヶ谷", 35.7049, 139.6358),
    ("荻窪", "東京", "荻窪", 35.7045, 139.6201),
    ("杉並", "東京", "杉並", 35.6995, 139.6364),
    ("練馬", "東京", "練馬", 35.7356, 139.6517),
    ("板橋", "東京", "板橋", 35.7512, 139.7092),
    ("吉祥寺", "東京", "吉祥寺", 35.7031, 139.5798),
    ("武蔵野", "東京", "武蔵野", 35.7177, 139.5661),
    ("三鷹", "東京", "三鷹", 35.7027, 139.5608),
    ("小金井", "東京", "小金井", 35.6995, 139.5030),
    ("国分寺", "東京", "国分寺", 35.7002, 139.4803),
    ("国立", "東京", "国立", 35.6840, 139.4414),
    ("立川", "東京", "立川", 35.6980, 139.4138),
    ("八王子", "東京", "八王子", 35.6556, 139.3389),
    ("町田", "東京", "町田", 35.5422, 139.4455),
    ("府中", "東京", "府中", 35.6722, 139.4804),
    ("調布", "東京", "調布", 35.6518, 139.5446),
    ("狛江", "東京", "狛江", 35.6348, 139.5787),
    ("多摩センター", "東京", "多摩", 35.6249, 139.4241),
    ("多摩", "東京", "多摩", 35.6370, 139.4463),
    ("日野", "東京", "日野", 35.6790, 139.3941),
    ("稲城", "東京", "稲城", 35.6380, 139.5045),
    ("青梅", "東京", "青梅", 35.7880, 139.2758),
    ("西東京", "東京", "西東京", 35.7256, 139.5383),
    ("小平", "東京", "小平", 35.7285, 139.4775),
    ("東村山", "東京", "東村山", 35.7547, 139.4685),
    ("葛飾", "東京", "葛飾", 35.7435, 139.8472),
    ("荒川", "東京", "荒川", 35.7361, 139.7834),
    ("葛西", "東京", "葛西", 35.6636, 139.8732),
    ("平井", "東京", "平井", 35.7064, 139.8425),
    ("港区", "東京", "港区", 35.6581, 139.7516),
    ("中央区", "東京", "中央区", 35.6706, 139.7720),
    ("千代田区", "東京", "千代田区", 35.6940, 139.7536),
    ("豊島区", "東京", "池袋", 35.7295, 139.7109),
    ("江東区", "東京", "江東区", 35.6729, 139.8174),
    ("台東区", "東京", "上野", 35.7126, 139.7800),
    ("墨田区", "東京", "錦糸町", 35.7107, 139.8015),
    ("品川区", "東京", "品川", 35.6092, 139.7302),
    ("目黒区", "東京", "中目黒", 35.6415, 139.6982),
    ("大田区", "東京", "蒲田", 35.5613, 139.7160),
    ("文京区", "東京", "文京区", 35.7081, 139.7522),
    ("北区", "東京", "北区", 35.7528, 139.7335),
    ("足立区", "東京", "北千住", 35.7750, 139.8045),
    ("江戸川区", "東京", "江戸川", 35.7066, 139.8683),
    # Kanagawa
    ("みなとみらい", "神奈川", "みなとみらい", 35.4565, 139.6326),
    ("桜木町", "神奈川", "桜木町", 35.4508, 139.6312),
    ("関内", "神奈川", "関内", 35.4438, 139.6369),
    ("元町", "神奈川", "横浜", 35.4410, 139.6494),
    ("新横浜", "神奈川", "新横浜", 35.5075, 139.6176),
    ("鶴見", "神奈川", "鶴見", 35.5086, 139.6761),
    ("横浜", "神奈川", "横浜", 35.4658, 139.6223),
    ("武蔵小杉", "神奈川", "武蔵小杉", 35.5764, 139.6596),
    ("溝の口", "神奈川", "溝の口", 35.5999, 139.6104),
    ("川崎", "神奈川", "川崎", 35.5314, 139.6969),
    ("鎌倉", "神奈川", "鎌倉", 35.3190, 139.5504),
    ("逗子", "神奈川", "逗子", 35.2957, 139.5804),
    ("葉山", "神奈川", "葉山", 35.2718, 139.5858),
    ("藤沢", "神奈川", "藤沢", 35.3388, 139.4876),
    ("江ノ島", "神奈川", "江ノ島", 35.3088, 139.4875),
    ("江の島", "神奈川", "江ノ島", 35.3088, 139.4875),
    ("片瀬", "神奈川", "江ノ島", 35.3088, 139.4875),
    ("茅ヶ崎", "神奈川", "茅ヶ崎", 35.3303, 139.4067),
    ("平塚", "神奈川", "平塚", 35.3275, 139.3497),
    ("小田原", "神奈川", "小田原", 35.2562, 139.1558),
    ("本厚木", "神奈川", "厚木", 35.4394, 139.3642),
    ("厚木", "神奈川", "厚木", 35.4394, 139.3642),
    ("海老名", "神奈川", "海老名", 35.4535, 139.3905),
    ("大和", "神奈川", "大和", 35.4874, 139.4576),
    ("相模大野", "神奈川", "相模原", 35.5322, 139.4378),
    ("橋本", "神奈川", "相模原", 35.5948, 139.3450),
    ("相模原", "神奈川", "相模原", 35.5815, 139.3709),
    ("横須賀", "神奈川", "横須賀", 35.2814, 139.6722),
    ("三浦", "神奈川", "三浦", 35.1442, 139.6208),
    # Saitama
    ("大宮", "埼玉", "大宮", 35.9063, 139.6240),
    ("浦和", "埼玉", "浦和", 35.8588, 139.6573),
    ("さいたま新都心", "埼玉", "さいたま新都心", 35.8940, 139.6339),
    ("さいたま", "埼玉", "さいたま", 35.9063, 139.6240),
    ("川口", "埼玉", "川口", 35.8016, 139.7176),
    ("川越", "埼玉", "川越", 35.9069, 139.4829),
    ("所沢", "埼玉", "所沢", 35.7867, 139.4733),
    ("熊谷", "埼玉", "熊谷", 36.1397, 139.3898),
    ("越谷", "埼玉", "越谷", 35.8878, 139.7857),
    ("春日部", "埼玉", "春日部", 35.9799, 139.7524),
    ("草加", "埼玉", "草加", 35.8285, 139.8035),
    ("戸田", "埼玉", "戸田", 35.8175, 139.6778),
    ("和光", "埼玉", "和光", 35.7812, 139.6058),
    ("飯能", "埼玉", "飯能", 35.8559, 139.3279),
    ("秩父", "埼玉", "秩父", 35.9917, 139.0854),
    # Chiba
    ("海浜幕張", "千葉", "幕張", 35.6484, 140.0419),
    ("幕張", "千葉", "幕張", 35.6500, 140.0420),
    ("千葉", "千葉", "千葉", 35.6131, 140.1134),
    ("船橋", "千葉", "船橋", 35.7016, 139.9854),
    ("津田沼", "千葉", "津田沼", 35.6913, 140.0203),
    ("習志野", "千葉", "習志野", 35.6808, 140.0268),
    ("柏", "千葉", "柏", 35.8622, 139.9708),
    ("松戸", "千葉", "松戸", 35.7844, 139.9007),
    ("市川", "千葉", "市川", 35.7290, 139.9081),
    ("浦安", "千葉", "浦安", 35.6659, 139.8931),
    ("流山", "千葉", "流山", 35.8563, 139.9026),
    ("成田", "千葉", "成田", 35.7779, 140.3136),
    ("木更津", "千葉", "木更津", 35.3814, 139.9261),
    ("館山", "千葉", "館山", 34.9964, 139.8698),
    ("銚子", "千葉", "銚子", 35.7347, 140.8269),
    # North Kanto
    ("つくば", "茨城", "つくば", 36.0825, 140.1117),
    ("水戸", "茨城", "水戸", 36.3708, 140.4760),
    ("土浦", "茨城", "土浦", 36.0789, 140.2058),
    ("日立", "茨城", "日立", 36.5906, 140.6626),
    ("宇都宮", "栃木", "宇都宮", 36.5590, 139.8984),
    ("小山", "栃木", "小山", 36.3130, 139.8065),
    ("日光", "栃木", "日光", 36.7199, 139.6982),
    ("高崎", "群馬", "高崎", 36.3225, 139.0128),
    ("前橋", "群馬", "前橋", 36.3834, 139.0731),
    ("太田", "群馬", "太田", 36.2943, 139.3792),
    # Osaka
    ("梅田", "大阪", "梅田", 34.7025, 135.4959),
    ("大阪駅", "大阪", "梅田", 34.7025, 135.4959),
    ("新大阪", "大阪", "新大阪", 34.7335, 135.5003),
    ("難波", "大阪", "難波", 34.6659, 135.5013),
    ("なんば", "大阪", "難波", 34.6659, 135.5013),
    ("心斎橋", "大阪", "心斎橋", 34.6751, 135.5002),
    ("本町", "大阪", "本町", 34.6820, 135.5006),
    ("淀屋橋", "大阪", "淀屋橋", 34.6924, 135.5012),
    ("天王寺", "大阪", "天王寺", 34.6475, 135.5135),
    ("阿倍野", "大阪", "天王寺", 34.6458, 135.5139),
    ("京橋", "大阪", "京橋", 34.6966, 135.5341),
    ("十三", "大阪", "十三", 34.7200, 135.4819),
    ("野田阪神", "大阪", "福島・野田", 34.6946, 135.4754),
    ("江坂", "大阪", "江坂", 34.7586, 135.4970),
    ("吹田", "大阪", "吹田", 34.7623, 135.5240),
    ("豊中", "大阪", "豊中", 34.7873, 135.4614),
    ("茨木", "大阪", "茨木", 34.8165, 135.5683),
    ("堺", "大阪", "堺", 34.5733, 135.4830),
    ("高槻", "大阪", "高槻", 34.8515, 135.6177),
    ("枚方", "大阪", "枚方", 34.8165, 135.6494),
    ("東大阪", "大阪", "東大阪", 34.6793, 135.6009),
    ("花園", "大阪", "東大阪", 34.6691, 135.6263),
    ("八尾", "大阪", "八尾", 34.6268, 135.6008),
    ("大阪狭山", "大阪", "大阪狭山", 34.5046, 135.5546),
    ("泉佐野", "大阪", "泉佐野", 34.4097, 135.3177),
    ("長居", "大阪", "長居", 34.6095, 135.5133),
    ("住之江", "大阪", "住之江", 34.6098, 135.4820),
    ("西成", "大阪", "西成", 34.6373, 135.4959),
    ("浪速", "大阪", "難波", 34.6596, 135.4995),
    ("北区", "大阪", "梅田", 34.7055, 135.5015),
    ("中央区", "大阪", "心斎橋", 34.6812, 135.5092),
    # Kyoto
    ("四条", "京都", "四条烏丸", 35.0037, 135.7595),
    ("烏丸", "京都", "四条烏丸", 35.0037, 135.7595),
    ("河原町", "京都", "河原町", 35.0038, 135.7689),
    ("祇園", "京都", "祇園", 35.0037, 135.7756),
    ("三条", "京都", "三条", 35.0090, 135.7722),
    ("伏見", "京都", "伏見", 34.9359, 135.7615),
    ("宇治", "京都", "宇治", 34.8843, 135.7998),
    ("京都駅", "京都", "京都駅", 34.9858, 135.7588),
    ("京都", "京都", "京都", 35.0037, 135.7595),
    # Hyogo
    ("三宮", "兵庫", "神戸三宮", 34.6933, 135.1955),
    ("三ノ宮", "兵庫", "神戸三宮", 34.6946, 135.1950),
    ("元町", "兵庫", "神戸元町", 34.6895, 135.1875),
    ("神戸", "兵庫", "神戸", 34.6933, 135.1955),
    ("姫路", "兵庫", "姫路", 34.8271, 134.6908),
    ("西宮", "兵庫", "西宮", 34.7376, 135.3414),
    ("芦屋", "兵庫", "芦屋", 34.7270, 135.3043),
    ("尼崎", "兵庫", "尼崎", 34.7318, 135.4322),
    ("宝塚", "兵庫", "宝塚", 34.7998, 135.3600),
    ("伊丹", "兵庫", "伊丹", 34.7844, 135.4016),
    ("明石", "兵庫", "明石", 34.6491, 134.9927),
    ("加古川", "兵庫", "加古川", 34.7676, 134.8396),
    ("淡路", "兵庫", "淡路", 34.4384, 134.9091),
    # Other Kansai
    ("びわこ", "滋賀", "大津", 35.0253, 135.8622),
    ("草津", "滋賀", "草津", 35.0226, 135.9612),
    ("大津", "滋賀", "大津", 35.0038, 135.8648),
    ("彦根", "滋賀", "彦根", 35.2725, 136.2633),
    ("橿原", "奈良", "橿原", 34.5094, 135.7929),
    ("生駒", "奈良", "生駒", 34.6919, 135.7007),
    ("奈良", "奈良", "奈良", 34.6808, 135.8194),
    ("和歌山", "和歌山", "和歌山", 34.2323, 135.1917),
    # Aichi & Tokai
    ("名駅", "愛知", "名古屋", 35.1709, 136.8815),
    ("名古屋駅", "愛知", "名古屋", 35.1709, 136.8815),
    ("栄", "愛知", "栄", 35.1699, 136.9082),
    ("大須", "愛知", "大須", 35.1592, 136.9028),
    ("金山", "愛知", "金山", 35.1430, 136.9008),
    ("千種", "愛知", "千種", 35.1703, 136.9308),
    ("名古屋", "愛知", "名古屋", 35.1709, 136.8815),
    ("岡崎", "愛知", "岡崎", 34.9554, 137.1743),
    ("豊橋", "愛知", "豊橋", 34.7629, 137.3819),
    ("豊田", "愛知", "豊田", 35.0875, 137.1563),
    ("一宮", "愛知", "一宮", 35.3037, 136.7972),
    ("春日井", "愛知", "春日井", 35.2477, 136.9722),
    ("刈谷", "愛知", "刈谷", 34.9912, 137.0085),
    ("浜松", "静岡", "浜松", 34.7038, 137.7347),
    ("静岡", "静岡", "静岡", 34.9717, 138.3891),
    ("沼津", "静岡", "沼津", 35.1032, 138.8598),
    ("三島", "静岡", "三島", 35.1264, 138.9110),
    ("富士", "静岡", "富士", 35.1514, 138.6512),
    ("熱海", "静岡", "熱海", 35.0962, 139.0717),
    ("岐阜", "岐阜", "岐阜", 35.4095, 136.7566),
    ("大垣", "岐阜", "大垣", 35.3669, 136.6177),
    ("高山", "岐阜", "高山", 36.1461, 137.2521),
    ("四日市", "三重", "四日市", 34.9672, 136.6184),
    ("津", "三重", "津", 34.7341, 136.5105),
    ("鈴鹿", "三重", "鈴鹿", 34.8825, 136.5844),
    ("伊勢", "三重", "伊勢", 34.4914, 136.7097),
    # Hokkaido & Tohoku
    ("大通", "北海道", "札幌", 43.0604, 141.3544),
    ("すすきの", "北海道", "札幌", 43.0554, 141.3534),
    ("札幌", "北海道", "札幌", 43.0686, 141.3508),
    ("旭川", "北海道", "旭川", 43.7627, 142.3586),
    ("函館", "北海道", "函館", 41.7737, 140.7264),
    ("帯広", "北海道", "帯広", 42.9180, 143.2020),
    ("釧路", "北海道", "釧路", 42.9906, 144.3820),
    ("苫小牧", "北海道", "苫小牧", 42.6395, 141.5966),
    ("小樽", "北海道", "小樽", 43.1977, 140.9937),
    ("北見", "北海道", "北見", 43.8037, 143.8975),
    ("千歳", "北海道", "千歳", 42.8280, 141.6525),
    ("石巻", "宮城", "石巻", 38.4344, 141.3029),
    ("気仙沼", "宮城", "気仙沼", 38.9081, 141.5700),
    ("仙台", "宮城", "仙台", 38.2601, 140.8824),
    ("青森", "青森", "青森", 40.8288, 140.7349),
    ("弘前", "青森", "弘前", 40.5990, 140.4849),
    ("八戸", "青森", "八戸", 40.5091, 141.4310),
    ("盛岡", "岩手", "盛岡", 39.7016, 141.1365),
    ("陸前高田", "岩手", "陸前高田", 39.0152, 141.6300),
    ("釜石", "岩手", "釜石", 39.2758, 141.8856),
    ("秋田", "秋田", "秋田", 39.7170, 140.1297),
    ("山形", "山形", "山形", 38.2486, 140.3275),
    ("郡山", "福島", "郡山", 37.3982, 140.3885),
    ("いわき", "福島", "いわき", 37.0582, 140.8923),
    ("会津若松", "福島", "会津若松", 37.4947, 139.9298),
    ("南相馬", "福島", "南相馬", 37.6422, 140.9572),
    ("福島", "福島", "福島", 37.7542, 140.4592),
    # Hokuriku & Koshinetsu
    ("新潟", "新潟", "新潟", 37.9122, 139.0616),
    ("長岡", "新潟", "長岡", 37.4479, 138.8539),
    ("上越", "新潟", "上越", 37.1479, 138.2361),
    ("富山", "富山", "富山", 36.7016, 137.2133),
    ("高岡", "富山", "高岡", 36.7417, 137.0150),
    ("輪島", "石川", "輪島", 37.3905, 136.8992),
    ("珠洲", "石川", "珠洲", 37.4368, 137.2607),
    ("七尾", "石川", "七尾", 37.0431, 136.9675),
    ("能登", "石川", "能登", 37.3020, 137.1490),
    ("金沢", "石川", "金沢", 36.5781, 136.6480),
    ("福井", "福井", "福井", 36.0619, 136.2235),
    ("甲府", "山梨", "甲府", 35.6672, 138.5689),
    ("富士吉田", "山梨", "富士吉田", 35.4875, 138.8079),
    ("長野", "長野", "長野", 36.6431, 138.1887),
    ("松本", "長野", "松本", 36.2309, 137.9644),
    ("上田", "長野", "上田", 36.3965, 138.2496),
    ("軽井沢", "長野", "軽井沢", 36.3489, 138.5969),
    # Chugoku & Shikoku
    ("広島", "広島", "広島", 34.3977, 132.4754),
    ("福山", "広島", "福山", 34.4892, 133.3614),
    ("呉", "広島", "呉", 34.2492, 132.5656),
    ("尾道", "広島", "尾道", 34.4089, 133.2049),
    ("岡山", "岡山", "岡山", 34.6665, 133.9185),
    ("倉敷", "岡山", "倉敷", 34.6020, 133.7654),
    ("津山", "岡山", "津山", 35.0558, 134.0020),
    ("鳥取", "鳥取", "鳥取", 35.4938, 134.2260),
    ("米子", "鳥取", "米子", 35.4234, 133.3371),
    ("松江", "島根", "松江", 35.4641, 133.0637),
    ("出雲", "島根", "出雲", 35.3610, 132.7568),
    ("下関", "山口", "下関", 33.9506, 130.9225),
    ("山口", "山口", "山口", 34.1731, 131.4807),
    ("宇部", "山口", "宇部", 33.9516, 131.2467),
    ("徳島", "徳島", "徳島", 34.0746, 134.5514),
    ("高松", "香川", "高松", 34.3507, 134.0466),
    ("松山", "愛媛", "松山", 33.8400, 132.7515),
    ("今治", "愛媛", "今治", 34.0645, 132.9935),
    ("高知", "高知", "高知", 33.5670, 133.5435),
    # Kyushu & Okinawa
    ("天神", "福岡", "天神", 33.5914, 130.3989),
    ("博多", "福岡", "博多", 33.5900, 130.4207),
    ("小倉", "福岡", "北九州・小倉", 33.8868, 130.8825),
    ("北九州", "福岡", "北九州", 33.8868, 130.8825),
    ("久留米", "福岡", "久留米", 33.3198, 130.5015),
    ("糸島", "福岡", "糸島", 33.5629, 130.1956),
    ("福岡", "福岡", "福岡", 33.5902, 130.4017),
    ("佐賀", "佐賀", "佐賀", 33.2643, 130.2974),
    ("佐世保", "長崎", "佐世保", 33.1642, 129.7259),
    ("長崎", "長崎", "長崎", 32.7525, 129.8705),
    ("阿蘇", "熊本", "阿蘇", 32.9481, 131.1235),
    ("大津町", "熊本", "大津町", 32.8777, 130.8692),
    ("美咲野", "熊本", "大津町", 32.8777, 130.8692),
    ("熊本", "熊本", "熊本", 32.8025, 130.7079),
    ("別府", "大分", "別府", 33.2846, 131.4912),
    ("大分", "大分", "大分", 33.2327, 131.6067),
    ("宮崎", "宮崎", "宮崎", 31.9158, 131.4317),
    ("鹿児島", "鹿児島", "鹿児島", 31.5838, 130.5416),
    ("那覇", "沖縄", "那覇", 26.2145, 127.6792),
    ("沖縄市", "沖縄", "沖縄市", 26.3344, 127.8056),
    ("北谷", "沖縄", "北谷", 26.3168, 127.7573),
    ("浦添", "沖縄", "浦添", 26.2458, 127.7219),
    ("宜野湾", "沖縄", "宜野湾", 26.2816, 127.7786),
    ("名護", "沖縄", "名護", 26.5915, 127.9773),
    ("石垣", "沖縄", "石垣", 24.3407, 124.1556),
    ("宮古島", "沖縄", "宮古島", 24.8055, 125.2811),
]

PLACES_BY_PREF: dict[str, list[tuple[str, str, str, float, float]]] = {}
for _pl in PLACES:
    PLACES_BY_PREF.setdefault(_pl[1], []).append(_pl)
for _k in PLACES_BY_PREF:
    PLACES_BY_PREF[_k].sort(key=lambda x: len(x[0]), reverse=True)
PLACES_SORTED_ALL = sorted(PLACES, key=lambda x: len(x[0]), reverse=True)

# Greenbird team name / slug -> (pref_short, label, lat, lng)
GREENBIRD_TEAMS: dict[str, tuple[str, str, float, float]] = {
    "omotesando": ("東京", "表参道", 35.6652, 139.7125),
    "shibuya": ("東京", "渋谷", 35.6580, 139.7016),
    "shibuyadogenzaka": ("東京", "渋谷道玄坂", 35.6584, 139.6968),
    "shinjuku": ("東京", "新宿", 35.6909, 139.7003),
    "2chome": ("東京", "新宿二丁目", 35.6905, 139.7070),
    "kabukicho": ("東京", "新宿歌舞伎町", 35.6940, 139.7034),
    "shimokitazawa": ("東京", "下北沢", 35.6613, 139.6680),
    "daikanyama": ("東京", "代官山", 35.6481, 139.7031),
    "akasaka": ("東京", "赤坂", 35.6723, 139.7363),
    "roppongi": ("東京", "六本木", 35.6628, 139.7314),
    "akabane": ("東京", "赤羽", 35.7777, 139.7210),
    "koenji": ("東京", "高円寺", 35.7053, 139.6497),
    "nakano": ("東京", "中野", 35.7058, 139.6658),
    "kichijoji": ("東京", "吉祥寺", 35.7031, 139.5798),
    "ikebukuro": ("東京", "池袋", 35.7295, 139.7109),
    "asakusa": ("東京", "浅草", 35.7120, 139.7982),
    "ueno": ("東京", "上野", 35.7141, 139.7774),
    "otemachi": ("東京", "大手町", 35.6867, 139.7660),
    "ginza": ("東京", "銀座", 35.6717, 139.7650),
    "shinagawa": ("東京", "品川", 35.6285, 139.7388),
    "tamacenter": ("東京", "多摩センター", 35.6249, 139.4241),
    "machida": ("東京", "町田", 35.5422, 139.4455),
    "hachioji": ("東京", "八王子", 35.6556, 139.3389),
    "tachikawa": ("東京", "立川", 35.6980, 139.4138),
    "fuchu": ("東京", "府中", 35.6722, 139.4804),
    "chofu": ("東京", "調布", 35.6518, 139.5446),
    "setagaya": ("東京", "世田谷", 35.6466, 139.6532),
    "sangenjaya": ("東京", "三軒茶屋", 35.6436, 139.6713),
    "jiyugaoka": ("東京", "自由が丘", 35.6073, 139.6686),
    "futakotamagawa": ("東京", "二子玉川", 35.6115, 139.6268),
    "yokohama": ("神奈川", "横浜", 35.4658, 139.6223),
    "kamakura": ("神奈川", "鎌倉", 35.3190, 139.5504),
    "enoshima": ("神奈川", "江ノ島", 35.3088, 139.4875),
    "fujisawa": ("神奈川", "藤沢", 35.3388, 139.4876),
    "kawasaki": ("神奈川", "川崎", 35.5314, 139.6969),
    "musashikosugi": ("神奈川", "武蔵小杉", 35.5764, 139.6596),
    "yokosuka": ("神奈川", "横須賀", 35.2814, 139.6722),
    "chiba": ("千葉", "千葉", 35.6131, 140.1134),
    "kashiwa": ("千葉", "柏", 35.8622, 139.9708),
    "funabashi": ("千葉", "船橋", 35.7016, 139.9854),
    "saitama": ("埼玉", "さいたま", 35.9063, 139.6240),
    "omiya": ("埼玉", "大宮", 35.9063, 139.6240),
    "kawagoe": ("埼玉", "川越", 35.9069, 139.4829),
    "sapporo": ("北海道", "札幌", 43.0686, 141.3508),
    "sendai": ("宮城", "仙台", 38.2601, 140.8824),
    "niigata": ("新潟", "新潟", 37.9122, 139.0616),
    "kanazawa": ("石川", "金沢", 36.5781, 136.6480),
    "nagano": ("長野", "長野", 36.6431, 138.1887),
    "nagoya": ("愛知", "名古屋", 35.1709, 136.8815),
    "shizuoka": ("静岡", "静岡", 34.9717, 138.3891),
    "hamamatsu": ("静岡", "浜松", 34.7038, 137.7347),
    "kyoto": ("京都", "京都", 35.0037, 135.7595),
    "osaka": ("大阪", "大阪", 34.7025, 135.4959),
    "osaka-sayama": ("大阪", "大阪狭山", 34.5046, 135.5546),
    "kobe": ("兵庫", "神戸", 34.6933, 135.1955),
    "himeji": ("兵庫", "姫路", 34.8271, 134.6908),
    "nara": ("奈良", "奈良", 34.6808, 135.8194),
    "okayama": ("岡山", "岡山", 34.6665, 133.9185),
    "hiroshima": ("広島", "広島", 34.3977, 132.4754),
    "takamatsu": ("香川", "高松", 34.3507, 134.0466),
    "matsuyama": ("愛媛", "松山", 33.8400, 132.7515),
    "fukuoka": ("福岡", "福岡", 33.5902, 130.4017),
    "kitakyushu": ("福岡", "北九州", 33.8868, 130.8825),
    "nagasaki": ("長崎", "長崎", 32.7525, 129.8705),
    "kumamoto": ("熊本", "熊本", 32.8025, 130.7079),
    "aso_ozu": ("熊本", "阿蘇・大津", 32.8777, 130.8692),
    "oita": ("大分", "大分", 33.2327, 131.6067),
    "miyazaki": ("宮崎", "宮崎", 31.9158, 131.4317),
    "kagoshima": ("鹿児島", "鹿児島", 31.5838, 130.5416),
    "okinawa": ("沖縄", "那覇", 26.2145, 127.6792),
    "naha": ("沖縄", "那覇", 26.2145, 127.6792),
}

# Exclude online-only / overseas-only / non-volunteer commercial items
EXCLUDE_PATTERNS = re.compile(
    r"(オンラインのみ|オンライン限定|完全オンライン|完全リモート|Zoom開催|ZOOM開催|"
    r"YouTube\s*Live|Youtube\s*Live|ウェビナー|Webセミナー|WEBセミナー|"
    r"海外ボランティア|スタディツアー|フィリピン|カンボジア|ベトナム|タイの子供|ネパール|インド|アフリカ|"
    r"副業セミナー|投資セミナー|不動産投資|ネットワークビジネス|街コン|婚活パーティー|恋活パーティー|"
    r"空き家の見守りサービス|実施エリア告知|プロにお任せ|"
    r"占い|タロット|スピリチュアル|物品寄付のみ)",
    re.I,
)

# For general event portals (kokuchpro / tunagate), require clear volunteer relevance
VOLUNTEER_RELEVANCE = re.compile(
    r"(ボランティア|ごみ拾い|ゴミ拾い|清掃|クリーン|おそうじ|お掃除|子ども食堂|こども食堂|"
    r"学習支援|フードバンク|フードパントリー|傾聴|見守り|保護犬|保護猫|譲渡会|里親|"
    r"災害|防災|被災地|復興|チャリティ|チャリティー|地域貢献|社会貢献|プロボノ|"
    r"福祉|介護|障がい|障害者|手話|点字|自然保護|植樹|里山|森づくり|ビーチクリーン|"
    r"スポーツボランティア|大会スタッフ|運営スタッフ|子ども支援|居場所づくり|多文化|日本語支援)",
    re.I,
)

SOURCE_META = {
    "activo": {"id": "activo", "name": "activo（アクティボ）", "url": "https://activo.jp/"},
    "vokatsu": {"id": "vokatsu", "name": "ぼ活！（日本財団）", "url": "https://vokatsu.jp/volunteers/"},
    "greenbird": {"id": "greenbird", "name": "グリーンバード", "url": "https://www.greenbird.jp/team/"},
    "kokuchpro": {"id": "kokuchpro", "name": "こくちーずプロ", "url": "https://www.kokuchpro.com/feature/%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/"},
    "tunagate": {"id": "tunagate", "name": "つなげーと", "url": "https://tunagate.com/search/all/33068"},
    "tvac": {"id": "tvac", "name": "ボラ市民ウェブ", "url": "https://www.tvac.or.jp/sagasu/?cat=volunteer"},
    "otagaisama": {"id": "otagaisama", "name": "世田谷ボランティア協会", "url": "https://otagaisama.or.jp/volunteer"},
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def fetch_text(url: str, timeout: int = 14) -> str | None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ja,en;q=0.5",
        },
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410, 403):
                return None
            if attempt == 0:
                time.sleep(0.8)
        except Exception:
            if attempt == 0:
                time.sleep(0.8)
    return None


def strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def clean_title(text: str) -> str:
    t = html.unescape(text or "")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 110:
        t = t[:109].rstrip() + "…"
    return t


def clean_desc(text: str, limit: int = 160) -> str:
    if not text:
        return ""
    t = html.unescape(text)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t


# 公開する説明文・日程文の上限 (掲載元の紹介文を転載しない。 主催者名など事実の短い文だけを出す)
PUBLIC_TEXT_LIMIT = 60


def public_desc(text: str) -> str:
    t = re.sub(r"\s+", " ", html.unescape(text or "")).strip()
    if len(t) > PUBLIC_TEXT_LIMIT:
        t = t[: PUBLIC_TEXT_LIMIT - 1].rstrip() + "…"
    return t


def has_clock_time(text: str) -> bool:
    return bool(re.search(r"\d{1,2}[:：]\d{2}", text or ""))


def public_schedule(text: str, schedule_type: str) -> str:
    # 日程の欄に団体の募集文がそのまま入る事がある。 長い物は日付つきなら切り詰め、 随時募集は定型文にする
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= PUBLIC_TEXT_LIMIT:
        return t
    if schedule_type == "dated":
        return t[: PUBLIC_TEXT_LIMIT - 1].rstrip() + "…"
    return "随時募集中（詳細は掲載元）"


def parse_json_ld_events(html_body: str) -> list[dict[str, Any]]:
    blocks = re.findall(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_body,
        re.S | re.I,
    )
    out: list[dict[str, Any]] = []
    for raw in blocks:
        raw = raw.strip()
        if not raw:
            continue
        obj = None
        try:
            obj = json.loads(raw, strict=False)
        except Exception:
            cleaned = re.sub(r"[\x00-\x1f]", " ", raw)
            try:
                obj = json.loads(cleaned, strict=False)
            except Exception:
                continue
        stack = obj if isinstance(obj, list) else [obj]
        while stack:
            item = stack.pop(0)
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                stack.extend(item["@graph"])
            t = item.get("@type")
            types = t if isinstance(t, list) else [t]
            if any(x in ("Event", "SocialEvent") for x in types):
                out.append(item)
            elif "ItemList" in types and isinstance(item.get("itemListElement"), list):
                for el in item["itemListElement"]:
                    if isinstance(el, dict):
                        stack.append(el.get("item", el))
    return out


def parse_iso_jst(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    s = str(raw).strip()
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m and "+" not in s and "Z" not in s:
        y, mo, d, h, mi, sec = (int(x or 0) for x in m.groups())
        try:
            return dt.datetime(y, mo, d, h, mi, sec, tzinfo=JST)
        except ValueError:
            return None
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    s = re.sub(r"Z$", "+00:00", s)
    try:
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=JST)
        return parsed.astimezone(JST)
    except ValueError:
        return None


def resolve_md_jst(month: int, day: int, hour: int, minute: int, now: dt.datetime, year_hint: int | None = None) -> dt.datetime | None:
    year = year_hint or now.year
    if year_hint is None and month < now.month - 1:
        year += 1
    try:
        cand = dt.datetime(year, month, day, hour, minute, tzinfo=JST)
    except ValueError:
        return None
    if year_hint is None and cand < now - dt.timedelta(days=45):
        try:
            cand = dt.datetime(year + 1, month, day, hour, minute, tzinfo=JST)
        except ValueError:
            return None
    return cand


def parse_japanese_date_range(text: str, now: dt.datetime) -> tuple[dt.datetime | None, dt.datetime | None]:
    if not text:
        return None, None
    s = text.replace("：", ":").replace("～", "~").replace("〜", "~")
    # 2027年2月23日(火) 08:00~14:30
    m = re.search(
        r"(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})日?(?:\([^)]*\)|（[^）]*）)?\s*(?:(\d{1,2}):(\d{2})(?:\s*[~-]\s*(\d{1,2}):(\d{2}))?)?",
        s,
    )
    if m:
        y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
        sh = int(m.group(4)) if m.group(4) else 9
        sm = int(m.group(5)) if m.group(5) else 0
        try:
            start = dt.datetime(y, mo, da, sh, sm, tzinfo=JST)
        except ValueError:
            return None, None
        if m.group(6) and m.group(7):
            eh, em = int(m.group(6)), int(m.group(7))
            try:
                end = dt.datetime(y, mo, da, eh, em, tzinfo=JST)
                if end <= start:
                    end = start + dt.timedelta(hours=2)
            except ValueError:
                end = start + dt.timedelta(hours=2)
        else:
            end = start + dt.timedelta(hours=3)
        return start, end

    # 12/19(土) 10:00~12:00 or 12月19日(土)
    m2 = re.search(
        r"(?<!\d)(\d{1,2})[/月](\d{1,2})日?(?:\([^)]*\)|（[^）]*）)?\s*(?:(\d{1,2}):(\d{2})(?:\s*[~-]\s*(\d{1,2}):(\d{2}))?)?",
        s,
    )
    if m2:
        mo, da = int(m2.group(1)), int(m2.group(2))
        if not (1 <= mo <= 12 and 1 <= da <= 31):
            return None, None
        sh = int(m2.group(3)) if m2.group(3) else 9
        sm = int(m2.group(4)) if m2.group(4) else 0
        start = resolve_md_jst(mo, da, sh, sm, now)
        if not start:
            return None, None
        if m2.group(5) and m2.group(6):
            eh, em = int(m2.group(5)), int(m2.group(6))
            try:
                end = start.replace(hour=eh, minute=em)
                if end <= start:
                    end = start + dt.timedelta(hours=2)
            except ValueError:
                end = start + dt.timedelta(hours=2)
        else:
            end = start + dt.timedelta(hours=3)
        return start, end
    return None, None


def detect_pref(text: str) -> str | None:
    if not text:
        return None
    for full, p in PREF_BY_FULL.items():
        if full in text:
            return p[0]
    for short, p in PREF_BY_SHORT.items():
        if short in text:
            return short
    return None


def jitter_coords(lat: float, lng: float, seed: str, spread_deg: float = 0.0022) -> tuple[float, float]:
    h = hashlib.md5(seed.encode("utf-8")).digest()
    angle = (int.from_bytes(h[:2], "big") / 65535.0) * 2.0 * math.pi
    radius = (0.25 + 0.75 * (int.from_bytes(h[2:4], "big") / 65535.0)) * spread_deg
    dlat = radius * math.cos(angle)
    dlng = radius * math.sin(angle) / max(0.3, math.cos(math.radians(lat)))
    return round(lat + dlat, 5), round(lng + dlng, 5)


def geocode_event(
    pref_hint: str | None,
    locality: str,
    venue: str,
    address: str,
    seed: str,
    lat: float | None = None,
    lng: float | None = None,
) -> tuple[float, float, str] | None:
    combined = " ".join(filter(None, [pref_hint or "", locality, venue, address]))
    pref = detect_pref(pref_hint or "") or detect_pref(address) or detect_pref(locality) or detect_pref(venue)

    matched_place = None
    if pref and pref in PLACES_BY_PREF:
        for kw, p_short, label, plat, plng in PLACES_BY_PREF[pref]:
            if kw in combined:
                matched_place = (p_short, label, plat, plng)
                break
    if not matched_place:
        for kw, p_short, label, plat, plng in PLACES_SORTED_ALL:
            if kw in combined:
                matched_place = (p_short, label, plat, plng)
                if not pref:
                    pref = p_short
                break

    if lat is not None and lng is not None and 20.0 <= lat <= 46.0 and 122.0 <= lng <= 154.0:
        if matched_place:
            area = f"{matched_place[0]}・{matched_place[1]}" if matched_place[1] != matched_place[0] else matched_place[0]
        elif pref:
            area = pref
        else:
            area = locality or "日本"
        return round(lat, 5), round(lng, 5), area

    if matched_place:
        p_short, label, plat, plng = matched_place
        jlat, jlng = jitter_coords(plat, plng, seed)
        area = f"{p_short}・{label}" if label != p_short else p_short
        return jlat, jlng, area

    if pref and pref in PREF_BY_SHORT:
        p = PREF_BY_SHORT[pref]
        jlat, jlng = jitter_coords(p[3], p[4], seed, spread_deg=0.0045)
        area = f"{pref}・{locality}" if locality and locality != pref and len(locality) <= 12 else pref
        return jlat, jlng, area

    return None


def classify_category(title: str, genre_hint: str = "", desc: str = "") -> str:
    text = f"{genre_hint} {title} {desc}".lower()
    if re.search(r"(disaster|災害|防災|被災|復興|能登|震災|炊き出し|水害|避難)", text):
        return "災害支援"
    if re.search(r"(animal|動物|保護犬|保護猫|犬猫|ネコ|猫の譲渡|里親|ドッグ|キャット|アニマル)", text):
        return "動物愛護"
    if re.search(r"(environment|ごみ拾い|ゴミ拾い|清掃|クリーン|おそうじ|お掃除|ビーチクリーン|自然|環境|里山|森林|植樹|農業|畑|エコ|ごみ|ゴミ)", text):
        return "環境・清掃"
    if re.search(r"(children|子ども|こども|子供|キッズ|中高生|小学生|学習支援|子ども食堂|こども食堂|保育|学童|子育て|児童|不登校|サンタ|遊び場|教育)", text):
        return "子ども・教育"
    if re.search(r"(welfare|medical|福祉|医療|高齢|シニア|介護|障がい|障害|手話|点字|傾聴|病院|骨髄|献血|パラスポーツ|バリアフリー|認知症|人権|フードバンク|フードパントリー)", text):
        return "福祉・医療"
    if re.search(r"(sports|スポーツ|マラソン|ランニング|駅伝|ラグビー|サッカー|バスケ|大会|陸上|自転車|トライアスロン|ウォーキング|フェス|イベント運営)", text):
        return "スポーツ・イベント"
    if re.search(r"(international|global|culture|art|国際|多文化|留学生|日本語|外国|文化|伝統|アート|音楽|演劇|美術館|博物館|観光|通訳)", text):
        return "国際・文化"
    return "地域・まちづくり"


def parse_fee(val: Any) -> tuple[int | None, str]:
    if val is None or val == "":
        return None, ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        n = int(round(val))
        if n == 0:
            return 0, "無料"
        if 0 < n <= 100000:
            return n, f"¥{n:,}"
        return None, ""
    s = str(val).strip()
    if "無料" in s or s == "0":
        return 0, "無料"
    m = re.search(r"([0-9,]+)\s*円?", s)
    if m:
        n = int(m.group(1).replace(",", ""))
        if n == 0:
            return 0, "無料"
        if 0 < n <= 100000:
            return n, f"¥{n:,}"
    return None, ""


def make_event(
    *,
    source: str,
    raw_id: str,
    title: str,
    category: str,
    schedule_type: str,
    start: dt.datetime | None,
    end: dt.datetime | None,
    schedule_text: str,
    pref_hint: str | None,
    locality: str,
    venue: str,
    address: str,
    url: str,
    now: dt.datetime,
    organizer: str = "",
    fee: int | None = None,
    fee_text: str = "",
    target: str = "",
    beginner: bool = False,
    one_day: bool = False,
    student_ok: bool = False,
    tags: list[str] | None = None,
    description: str = "",
    lat: float | None = None,
    lng: float | None = None,
    require_volunteer_kw: bool = False,
    shown_description: str | None = None,
    time_known: bool | None = None,
) -> dict[str, Any] | None:
    # description は分野・除外の判定にだけ使う。 画面に出す文は shown_description
    # (省くと description の短い抜粋)。 掲載元の紹介文を出さない時は "" を渡す
    title = clean_title(title)
    if not title or not url.startswith("http"):
        return None
    full_text = f"{title} {venue} {description}"
    if EXCLUDE_PATTERNS.search(full_text):
        return None
    if require_volunteer_kw and not VOLUNTEER_RELEVANCE.search(f"{title} {organizer} {description}"):
        return None

    if schedule_type == "dated":
        if not start:
            return None
        if not end or end <= start:
            end = start + dt.timedelta(hours=2)
        if end < now - dt.timedelta(hours=1):
            return None
        if start < now - dt.timedelta(days=14):
            return None
        if start > now + dt.timedelta(days=240):
            return None
        start_iso = start.isoformat(timespec="seconds")
        end_iso = end.isoformat(timespec="seconds")
        # 掲載元に時刻が無い日付は 9:00 を仮に入れているだけなので、 画面では日付だけを出す (allDay)
        if time_known is None:
            time_known = has_clock_time(schedule_text) if schedule_text else True
    else:
        start_iso = None
        end_iso = None

    seed = f"{source}:{raw_id}:{url}"
    geo = geocode_event(pref_hint, locality, venue, address, seed, lat=lat, lng=lng)
    if not geo:
        return None
    glat, glng, area = geo

    meta = SOURCE_META[source]
    clean_tags: list[str] = []
    for t in (tags or []):
        t = t.strip()
        if t and t not in clean_tags:
            clean_tags.append(t)
        if len(clean_tags) >= 4:
            break

    ev: dict[str, Any] = {
        "id": f"{source}-{raw_id}",
        "source": source,
        "sourceName": meta["name"],
        "title": title,
        "category": category,
        "scheduleType": schedule_type,
        "start": start_iso,
        "end": end_iso,
        "scheduleText": public_schedule(schedule_text, schedule_type),
        "area": area,
        "venue": clean_title(venue) if venue else area,
        "lat": glat,
        "lng": glng,
        "organizer": clean_title(organizer) if organizer else "",
        "fee": fee,
        "feeText": fee_text or ("無料" if fee == 0 else (f"¥{fee:,}" if fee is not None else "")),
        "target": clean_title(target) if target else "",
        "beginner": bool(beginner),
        "oneDay": bool(one_day or schedule_type == "dated"),
        "studentOk": bool(student_ok),
        "tags": clean_tags,
        "description": public_desc(description if shown_description is None else shown_description),
        "url": url,
    }
    if schedule_type == "dated" and time_known is False:
        ev["allDay"] = True
    return ev


# ---------------------------------------------------------------------------
# 1. activo (全国47都道府県 + 単発/国内 + イベント)
# ---------------------------------------------------------------------------
ACTIVO_CHAR_MAP = {
    "beginner": "初心者歓迎",
    "saturday_and_sunday": "土日中心",
    "volunteer_certificate": "活動証明書",
    "friends": "友達参加OK",
    "can_join_groups": "グループOK",
    "welcome_irregular_participation": "不定期OK",
    "high_schooler": "高校生OK",
    "college_students": "大学生歓迎",
}

def _parse_activo_page(body: str, pref_default: str | None, now: dt.datetime, seen_ids: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # Main search results on activo are <article class="resultBox ...">
    parts = re.split(r'(?=<article[^>]+class="[^"]*resultBox\b)', body)

    for chunk in parts[1:]:
        # Skip job ads (only keep volunteer listings: data-gtm-VorJ="vol")
        if 'data-gtm-VorJ="job"' in chunk or 'data-gtm-ecommerce-item-category="求人"' in chunk:
            continue

        m_link = re.search(r'href="(?:https://activo\.jp)?(/articles/(\d+)[^"]*)"', chunk)
        if not m_link:
            continue
        raw_id = m_link.group(2)
        if raw_id in seen_ids:
            continue

        online = re.search(r'data-gtm-ecommerce-is-online-available="([^"]*)"', chunk)
        wl_m = re.search(r'data-gtm-ecommerce-work-location="([^"]*)"', chunk)
        wl_raw_all = wl_m.group(1).strip() if wl_m else ""
        if online and online.group(1).strip() == "可":
            if not wl_raw_all or "オンライン" in wl_raw_all:
                continue

        pref_m = re.search(r'data-gtm-ecommerce-work-location-prefecture="([^"]*)"', chunk)
        genre_m = re.search(r'data-gtm-ecommerce-genre="([^"]*)"', chunk)
        style_m = re.search(r'data-gtm-ecommerce-activity-style="([^"]*)"', chunk)
        char_m = re.search(r'data-gtm-ecommerce-character="([^"]*)"', chunk)
        pos_m = re.search(r'data-gtm-ecommerce-target-positions="([^"]*)"', chunk)
        fee_m = re.search(r'data-gtm-ecommerce-activity-fee="([^"]*)"', chunk)
        cat3_m = re.search(r'data-gtm-ecommerce-item-category3="([^"]*)"', chunk)

        title_m = re.search(r'<h3 class="articleTitle">(.*?)</h3>', chunk, re.S)
        org_m = re.search(r'<div class="isUserName">(.*?)</div>', chunk, re.S)
        desc_m = re.search(r'<p class="[^"]*resultDesc[^"]*">(.*?)</p>', chunk, re.S)
        main_lbl_m = re.search(r'<li class="p_label isMain">(.*?)</li>', chunk, re.S)

        if not title_m:
            continue
        title = strip_html(title_m.group(1))
        organizer = strip_html(org_m.group(1)) if org_m else ""
        desc = strip_html(desc_m.group(1)) if desc_m else ""
        main_label = strip_html(main_lbl_m.group(1)) if main_lbl_m else ""

        # Skip overseas, paid jobs/interns, donations-only
        if any(k in main_label for k in ("海外", "物品寄付", "アルバイト", "職員", "副業")):
            continue

        # Parse location (prefer matching pref_default when multiple locations are listed)
        loc_entries = [x.strip() for x in wl_raw_all.split(",") if x.strip() and "海外" not in x and "オンライン" not in x]
        pref_entries = [x.strip() for x in (pref_m.group(1) if pref_m else "").split(",") if x.strip() and "海外" not in x]

        chosen_loc = ""
        if pref_default and loc_entries:
            for le in loc_entries:
                if le.startswith(pref_default):
                    chosen_loc = le
                    break
        if not chosen_loc and loc_entries:
            chosen_loc = loc_entries[0]

        if "海外" in wl_raw_all and not loc_entries:
            continue

        pref_hint = ""
        locality = ""
        if "_" in chosen_loc:
            pref_hint, locality = chosen_loc.split("_", 1)
        elif chosen_loc:
            pref_hint = chosen_loc
        if not pref_hint:
            if pref_default and pref_default in pref_entries:
                pref_hint = pref_default
            elif pref_entries:
                pref_hint = pref_entries[0]
            else:
                pref_hint = pref_default or ""

        venue_text = f"{pref_hint} {locality}".strip() if locality else pref_hint

        # Also extract visible location text when it's concise (not a giant 47-pref list)
        vis_loc_m = re.search(r'isGetActivityLocations[^>]*></div><div class="itemText">(.*?)</div>', chunk, re.S)
        if vis_loc_m:
            vis_loc = strip_html(vis_loc_m.group(1))
            if vis_loc and "海外" not in vis_loc and len(vis_loc) <= 45:
                venue_text = vis_loc

        # Target & Fee from visible elements
        vis_fee_m = re.search(r'isGetPrices[^>]*></div><div class="itemText">(.*?)</div>', chunk, re.S)
        vis_target_m = re.search(r'isPositionsAndAgeGroup[^>]*></div><div class="itemText">(.*?)</div>', chunk, re.S)
        fee_val, fee_str = parse_fee(strip_html(vis_fee_m.group(1)) if vis_fee_m else (fee_m.group(1) if fee_m else None))
        target_str = strip_html(vis_target_m.group(1)) if vis_target_m else ""

        # Schedule parsing
        style_raw = (style_m.group(1) if style_m else "").strip()
        start, end = parse_japanese_date_range(style_raw, now)
        if start and start >= now - dt.timedelta(hours=1):
            schedule_type = "dated"
            schedule_text = style_raw
        else:
            # Skip expired dated events
            if start and start < now - dt.timedelta(hours=1):
                continue
            schedule_type = "ongoing"
            schedule_text = style_raw.replace(",", "・") if style_raw else "随時募集中"

        chars = [c.strip() for c in (char_m.group(1) if char_m else "").split(",") if c.strip()]
        positions = [p.strip() for p in (pos_m.group(1) if pos_m else "").split(",") if p.strip()]
        genre_raw = genre_m.group(1) if genre_m else ""
        cat3 = cat3_m.group(1) if cat3_m else ""

        beginner = ("beginner" in chars) or ("初心者歓迎" in chunk)
        one_day = (schedule_type == "dated") or ("単発" in main_label) or (cat3 == "singly") or ("1日" in style_raw)
        student_ok = any(k in positions for k in ("high_schooler", "college_students", "junior_high_schooler", "vocational_school")) or ("学生" in target_str) or ("高校生" in title)

        tags: list[str] = []
        if beginner:
            tags.append("初心者歓迎")
        if one_day:
            tags.append("単発OK")
        if fee_val == 0:
            tags.append("無料")
        for ck in ("saturday_and_sunday", "volunteer_certificate", "friends"):
            if ck in chars and ACTIVO_CHAR_MAP[ck] not in tags:
                tags.append(ACTIVO_CHAR_MAP[ck])

        ev = make_event(
            source="activo",
            raw_id=raw_id,
            title=title,
            category=classify_category(title, genre_raw, desc),
            schedule_type=schedule_type,
            start=start,
            end=end,
            schedule_text=schedule_text,
            pref_hint=pref_hint,
            locality=locality,
            venue=venue_text,
            address=f"{venue_text} {desc[:80]}",
            url=f"https://activo.jp/articles/{raw_id}",
            now=now,
            organizer=organizer,
            fee=fee_val,
            fee_text=fee_str,
            target=target_str,
            beginner=beginner,
            one_day=one_day,
            student_ok=student_ok,
            tags=tags,
            description=desc,
            shown_description="",
        )
        if ev:
            seen_ids.add(raw_id)
            out.append(ev)
    return out


def fetch_activo(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    # Fetch single-day domestic + events first, then all 47 prefectures!
    pages: list[tuple[str, str | None]] = [
        ("https://activo.jp/singly", None),
        ("https://activo.jp/event", None),
    ] + [(f"https://activo.jp/{slug}", short) for short, _full, slug, _lat, _lng in PREFECTURES]

    def _get(item: tuple[str, str | None]) -> tuple[str | None, str | None]:
        url, pref = item
        return fetch_text(url, timeout=14), pref

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for body, pref in pool.map(_get, pages):
            if not body:
                continue
            results.extend(_parse_activo_page(body, pref, now, seen_ids))
    return results


# ---------------------------------------------------------------------------
# 2. ぼ活！（日本財団ボランティアセンター）
# ---------------------------------------------------------------------------
def fetch_vokatsu(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # Main volunteer pages (pages 1..4)
    for page in range(1, 5):
        url = "https://vokatsu.jp/volunteers/" if page == 1 else f"https://vokatsu.jp/volunteers/page/{page}/"
        body = fetch_text(url)
        if not body or "seminar-card__content" not in body:
            break
        blocks = re.split(r'(?=<article[^>]*class="[^"]*seminar-card|<div[^>]*class="[^"]*seminar-card\b)', body)
        for blk in blocks[1:]:
            if "募集終了" in blk or "受付終了" in blk:
                continue
            m_url = re.search(r'<h2 class="seminar-card__title">\s*<a href="(https://vokatsu\.jp/volunteer/[^"]+)"[^>]*>(.*?)</a>', blk, re.S)
            if not m_url:
                continue
            ev_url, raw_title = m_url.group(1), strip_html(m_url.group(2))
            if ev_url in seen_urls:
                continue
            seen_urls.add(ev_url)

            m_cat = re.search(r'<span class="seminar-card__category">(.*?)</span>', blk, re.S)
            m_exc = re.search(r'<div class="seminar-card__excerpt">(.*?)</div>', blk, re.S)
            metas = [strip_html(x) for x in re.findall(r'<span class="seminar-card__date">(.*?)</span>', blk, re.S)]
            tag_texts = [strip_html(x) for x in re.findall(r'class="tag tag--keyword"[^>]*>(.*?)</a>', blk, re.S)]

            date_raw = ""
            place_raw = ""
            for mt in metas:
                if mt.startswith("日程"):
                    date_raw = re.sub(r"^日程[:：]\s*", "", mt)
                elif mt.startswith("場所"):
                    place_raw = re.sub(r"^場所[:：]\s*", "", mt)

            if "オンライン" in place_raw and not detect_pref(place_raw):
                continue

            start, end = parse_japanese_date_range(date_raw, now)
            if start and start < now - dt.timedelta(hours=1):
                continue
            schedule_type = "dated" if start else "ongoing"
            schedule_text = date_raw or "随時募集中"

            cat_hint = strip_html(m_cat.group(1)) if m_cat else ""
            desc = strip_html(m_exc.group(1)) if m_exc else ""
            raw_id = hashlib.md5(ev_url.encode()).hexdigest()[:10]
            beginner = any(k in tag_texts for k in ("はじめて", "初心者歓迎"))
            one_day = ("単発" in tag_texts) or (schedule_type == "dated")
            student_ok = any(k in "".join(tag_texts) for k in ("高校生", "大学生", "学生", "誰でも"))

            ev = make_event(
                source="vokatsu",
                raw_id=raw_id,
                title=raw_title,
                category=classify_category(raw_title, cat_hint, desc),
                schedule_type=schedule_type,
                start=start,
                end=end,
                schedule_text=schedule_text,
                pref_hint=place_raw,
                locality=place_raw,
                venue=place_raw,
                address=f"{place_raw} {raw_title}",
                url=ev_url,
                now=now,
                organizer="ぼ活！（日本財団ボランティアセンター）",
                fee=0,
                fee_text="無料（詳細は公式）",
                beginner=beginner,
                one_day=one_day,
                student_ok=student_ok,
                tags=tag_texts[:4],
                description=desc,
                shown_description="",
            )
            if ev:
                results.append(ev)
        time.sleep(0.2)

    # Sports volunteer portal (/link/)
    body_link = fetch_text("https://vokatsu.jp/link/")
    if body_link:
        items = re.findall(r'<li class="list-volunteer-item">(.*?)</li>\s*(?=<li class="list-volunteer-item">|</ul>)', body_link, re.S)
        for item in items:
            m_ttl = re.search(r'<h2 class="volunteer-card-ttl">(.*?)</h2>', item, re.S)
            m_href = re.search(r'<a href="(https?://[^"]+)"', item)
            if not m_ttl or not m_href:
                continue
            ev_url = m_href.group(1)
            if ev_url in seen_urls:
                continue
            seen_urls.add(ev_url)
            title = strip_html(m_ttl.group(1))
            m_pref = re.search(r'<span class="volunteer-card-prefectures">(.*?)</span>', item, re.S)
            m_place = re.search(r'<li class="volunteer-card-place">.*?<span>(.*?)</span>', item, re.S)
            m_date = re.search(r'<li class="volunteer-card-date">(.*?)</li>', item, re.S)
            card_tags = [strip_html(t) for t in re.findall(r'<span class="volunteer-card-tag">(.*?)</span>', item, re.S)]

            pref_raw = strip_html(m_pref.group(1)) if m_pref else ""
            place_raw = strip_html(m_place.group(1)) if m_place else pref_raw
            date_raw = re.sub(r"^開催日時[:：]\s*", "", strip_html(m_date.group(1))) if m_date else ""
            start, end = parse_japanese_date_range(date_raw, now)
            if start and start < now - dt.timedelta(hours=1):
                continue

            raw_id = "sp-" + hashlib.md5((ev_url + title).encode()).hexdigest()[:8]
            ev = make_event(
                source="vokatsu",
                raw_id=raw_id,
                title=title,
                category=classify_category(title, " ".join(card_tags) + " スポーツ", ""),
                schedule_type="dated" if start else "ongoing",
                start=start,
                end=end,
                schedule_text=date_raw or "詳細は公式サイト",
                pref_hint=pref_raw,
                locality=place_raw,
                venue=place_raw,
                address=f"{pref_raw} {place_raw}",
                url=ev_url,
                now=now,
                organizer="ぼ活！スポボラポータル",
                fee=0,
                fee_text="無料",
                beginner=True,
                one_day=True,
                student_ok=True,
                tags=(card_tags + ["スポーツ"])[:4],
                description="ぼ活！スポーツボランティアポータル掲載のボランティア募集",
            )
            if ev:
                results.append(ev)

    return results


# ---------------------------------------------------------------------------
# 3. グリーンバード（全国ごみ拾いスケジュール）
# ---------------------------------------------------------------------------
def fetch_greenbird(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    body = fetch_text("https://www.greenbird.jp/team/", timeout=18)
    if not body:
        return results

    seen_keys: set[tuple[str, str]] = set()
    date_blocks = re.split(r'(?=<div class="block-schedule">)', body)
    for blk in date_blocks[1:]:
        my = re.search(r'<span class="year">(\d{4})</span>', blk)
        mm = re.search(r'<span class="month">(\d{1,2})</span>', blk)
        md = re.search(r'<span class="day">(\d{1,2})</span>', blk)
        if not (my and mm and md):
            continue
        y, mo, da = int(my.group(1)), int(mm.group(1)), int(md.group(1))
        if dt.date(y, mo, da) < now.date():
            continue
        if dt.date(y, mo, da) > (now + dt.timedelta(days=90)).date():
            continue

        for m in re.finditer(
            r'<a href="(https://www\.greenbird\.jp/team/([^/]+)/activity(?:/#act(\d+))?)"[^>]*>.*?'
            r'<div class="item-schedule-by-author-name">(.*?)</div>.*?'
            r'<div class="item-schedule-by-author-time">(.*?)</div>',
            blk,
            re.S,
        ):
            ev_url, slug, act_id, team_name, time_str = (
                m.group(1),
                m.group(2).lower(),
                m.group(3) or "0",
                strip_html(m.group(4)),
                strip_html(m.group(5)),
            )
            if slug in ("anaheim", "boston", "costamesa", "fiji", "italy", "paris", "srilanka", "sydney", "taipei", "singapore"):
                continue

            mt = re.search(r"(\d{1,2}):(\d{2})", time_str)
            sh, sm = (int(mt.group(1)), int(mt.group(2))) if mt else (10, 0)
            try:
                start = dt.datetime(y, mo, da, sh, sm, tzinfo=JST)
            except ValueError:
                continue
            if start < now:
                continue

            # Keep up to 3 upcoming dates per team so the list stays varied
            key = (slug, f"{y}-{mo:02d}-{da:02d}")
            if key in seen_keys:
                continue
            seen_keys.add(key)

            team_geo = GREENBIRD_TEAMS.get(slug)
            if team_geo:
                pref_hint, label, tlat, tlng = team_geo
                venue = f"グリーンバード {team_name}チーム（集合場所は公式案内）"
                address = f"{pref_hint} {label}"
            else:
                pref_hint, tlat, tlng = None, None, None
                venue = f"グリーンバード {team_name}チーム"
                address = team_name

            raw_id = f"{slug}-{y}{mo:02d}{da:02d}-{act_id}"
            ev = make_event(
                source="greenbird",
                raw_id=raw_id,
                title=f"グリーンバード {team_name} おそうじボランティア",
                category="環境・清掃",
                schedule_type="dated",
                start=start,
                end=start + dt.timedelta(hours=1, minutes=30),
                schedule_text=f"{y}年{mo}月{da}日 {sh:02d}:{sm:02d}〜",
                pref_hint=pref_hint,
                locality=team_name,
                venue=venue,
                address=address,
                url=ev_url,
                now=now,
                organizer=f"green bird {team_name}チーム",
                fee=0,
                fee_text="無料",
                target="どなたでも参加OK（手ぶら参加可）",
                beginner=True,
                one_day=True,
                student_ok=True,
                tags=["初心者歓迎", "単発OK", "無料", "手ぶらOK"],
                description="トング・ごみ袋は貸出あり。手ぶらで参加できる街の清掃・ごみ拾い活動",
                lat=tlat,
                lng=tlng,
            )
            if ev:
                results.append(ev)

    # Cap per team to at most 2 upcoming sessions so one team doesn't flood the map
    per_team: dict[str, int] = {}
    capped: list[dict[str, Any]] = []
    results.sort(key=lambda e: e["start"] or "")
    for ev in results:
        slug = ev["id"].split("-")[1]
        if per_team.get(slug, 0) >= 2:
            continue
        per_team[slug] = per_team.get(slug, 0) + 1
        capped.append(ev)
    return capped


# ---------------------------------------------------------------------------
# 4. こくちーずプロ（全国ボランティアイベント JSON-LD）
# ---------------------------------------------------------------------------
KOKUCHPRO_PAGES = [
    "https://www.kokuchpro.com/feature/%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/q-%E3%82%B4%E3%83%9F%E6%8B%BE%E3%81%84/",
    "https://www.kokuchpro.com/s/q-%E6%B8%85%E6%8E%83/",
    "https://www.kokuchpro.com/s/area-%E9%96%A2%E6%9D%B1/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E8%BF%91%E7%95%BF/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E4%B8%AD%E9%83%A8/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E4%B9%9D%E5%B7%9E/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E5%8C%97%E6%B5%B7%E9%81%93/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E6%9D%B1%E5%8C%97/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E4%B8%AD%E5%9B%BD/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
    "https://www.kokuchpro.com/s/area-%E5%9B%9B%E5%9B%BD/q-%E3%83%9C%E3%83%A9%E3%83%B3%E3%83%86%E3%82%A3%E3%82%A2/",
]


def fetch_kokuchpro(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for page_url in KOKUCHPRO_PAGES:
        body = fetch_text(page_url)
        if not body:
            continue
        for item in parse_json_ld_events(body):
            ev_url = str(item.get("url") or "")
            if not ev_url or ev_url in seen_urls:
                continue
            mode = str(item.get("eventAttendanceMode") or "")
            if "OnlineEventAttendanceMode" in mode:
                continue

            loc = item.get("location")
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            if not isinstance(loc, dict):
                continue
            if loc.get("@type") == "VirtualLocation":
                continue

            addr = loc.get("address")
            if isinstance(addr, dict):
                pref_hint = str(addr.get("addressRegion") or "")
                locality = str(addr.get("addressLocality") or "")
                street = str(addr.get("streetAddress") or "")
                addr_text = " ".join(filter(None, [pref_hint, locality, street]))
            else:
                pref_hint = ""
                locality = ""
                addr_text = str(addr or "")

            venue = str(loc.get("name") or "")
            if "オンライン" in venue or "Zoom" in venue:
                continue

            geo = loc.get("geo") if isinstance(loc.get("geo"), dict) else {}
            glat = float(geo["latitude"]) if geo.get("latitude") else None
            glng = float(geo["longitude"]) if geo.get("longitude") else None

            start = parse_iso_jst(item.get("startDate"))
            end = parse_iso_jst(item.get("endDate"))
            if not start:
                continue

            offers = item.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            fee_val, fee_str = parse_fee(offers.get("price") if isinstance(offers, dict) else None)

            org = item.get("organizer")
            org_name = str(org.get("name") or "") if isinstance(org, dict) else ""
            title = str(item.get("name") or "")
            desc = strip_html(str(item.get("description") or ""))
            raw_id = hashlib.md5(ev_url.encode()).hexdigest()[:10]

            ev = make_event(
                source="kokuchpro",
                raw_id=raw_id,
                title=title,
                category=classify_category(title, "", desc),
                schedule_type="dated",
                start=start,
                end=end,
                schedule_text="",
                pref_hint=pref_hint,
                locality=locality,
                venue=venue,
                address=addr_text,
                url=ev_url,
                now=now,
                organizer=org_name,
                fee=fee_val,
                fee_text=fee_str,
                beginner=("初心者" in title or "初心者" in desc or "初めて" in title or "歓迎" in title),
                one_day=True,
                student_ok=("学生" in title or "高校生" in title or "どなたでも" in desc),
                tags=[t for t in ("単発OK", "無料" if fee_val == 0 else "", "初心者歓迎" if ("初心者" in title or "初めて" in title) else "") if t],
                description=desc,
                shown_description="",
                lat=glat,
                lng=glng,
                require_volunteer_kw=True,
            )
            if ev:
                seen_urls.add(ev_url)
                results.append(ev)
        time.sleep(0.2)
    return results


# ---------------------------------------------------------------------------
# 5. つなげーと（ボランティアサークル・ゴミ拾いイベント）
# ---------------------------------------------------------------------------
def fetch_tunagate(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    urls = [
        ("https://tunagate.com/search/all/33068", None),
        ("https://tunagate.com/search/all/13", None),
        ("https://tunagate.com/search/tokyo/33068", "東京"),
        ("https://tunagate.com/search/kanagawa/33068", "神奈川"),
        ("https://tunagate.com/search/osaka/33068", "大阪"),
        ("https://tunagate.com/search/aichi/33068", "愛知"),
        ("https://tunagate.com/search/fukuoka/33068", "福岡"),
        ("https://tunagate.com/search/hokkaido/33068", "北海道"),
        ("https://tunagate.com/search/kyoto/33068", "京都"),
        ("https://tunagate.com/search/hyogo/33068", "兵庫"),
    ]
    card_re = re.compile(
        r'<a href="(/circle/\d+/events/(\d+))" class="ev26__link[^"]*">(.*?)</a>',
        re.S,
    )
    for page_url, pref_default in urls:
        body = fetch_text(page_url)
        if not body:
            continue
        for m in card_re.finditer(body):
            path, raw_id, inner = m.group(1), m.group(2), m.group(3)
            ev_url = "https://tunagate.com" + path
            if ev_url in seen_urls:
                continue
            seen_urls.add(ev_url)

            m_date = re.search(r'<span class="ev26__date">(.*?)</span>', inner, re.S)
            m_place = re.search(r'<span class="ev26__place[^"]*">(.*?)</span>', inner, re.S)
            m_title = re.search(r'<p class="ev26__title[^"]*">(.*?)</p>', inner, re.S)
            m_circle = re.search(r'<p class="ev26__circle[^"]*">(.*?)</p>', inner, re.S)

            date_text = strip_html(m_date.group(1)) if m_date else ""
            m_dt = re.search(r"(\d{1,2})/(\d{1,2})\([^)]+\)\s*(\d{1,2}):(\d{2})", date_text)
            if not m_dt:
                continue
            mo, da, sh, sm = (int(x) for x in m_dt.groups())
            start = resolve_md_jst(mo, da, sh, sm, now)
            if not start:
                continue

            pref_text = strip_html(m_place.group(1)) if m_place else (pref_default or "")
            title = strip_html(m_title.group(1)) if m_title else ""
            circle = strip_html(m_circle.group(1)) if m_circle else ""
            desc = f"主催サークル：{circle}（つなげーと）" if circle else "つなげーとの地域・ボランティア活動イベント"

            ev = make_event(
                source="tunagate",
                raw_id=raw_id,
                title=title,
                category=classify_category(title, circle, desc),
                schedule_type="dated",
                start=start,
                end=start + dt.timedelta(hours=2),
                schedule_text="",
                pref_hint=pref_text,
                locality="",
                venue=f"{pref_text}エリア（詳細は公式サイト）" if pref_text else "詳細は公式サイト",
                address=f"{pref_text} {title} {circle}",
                url=ev_url,
                now=now,
                organizer=circle,
                beginner=True,
                one_day=True,
                student_ok=True,
                tags=["単発OK", "初心者歓迎"],
                description=desc,
                require_volunteer_kw=True,
            )
            if ev:
                results.append(ev)
        time.sleep(0.2)
    return results


# ---------------------------------------------------------------------------
# 6. ボラ市民ウェブ（東京ボランティア・市民活動センター）
# ---------------------------------------------------------------------------
def fetch_tvac(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for page in range(1, 5):
        url = f"https://www.tvac.or.jp/sagasu/?cat=volunteer&page={page}"
        body = fetch_text(url)
        if not body:
            break
        items = re.findall(r'<li class="[^"]*volunteer[^"]*">\s*<a href="\./(\d+)"[^>]*>(.*?)</a>\s*</li>', body, re.S)
        if not items:
            break
        for raw_id, inner in items:
            if raw_id in seen_ids:
                continue
            seen_ids.add(raw_id)
            m_ttl = re.search(r'<div class="sagasuListTitle">(.*?)</div>', inner, re.S)
            if not m_ttl:
                continue
            title = strip_html(m_ttl.group(1))
            m_org = re.search(r'<span class="organiz">(.*?)</span>', inner, re.S)
            org = re.sub(r"^団体名[:：]\s*", "", strip_html(m_org.group(1))) if m_org else ""
            tags = [strip_html(t) for t in re.findall(r'<ul class="tags">(.*?)</ul>', inner, re.S) for t in re.findall(r'<li>(.*?)</li>', t, re.S)]

            start, end = parse_japanese_date_range(title, now)
            if start and start < now - dt.timedelta(hours=1):
                continue
            schedule_type = "dated" if start else "ongoing"
            schedule_text = "・".join([t for t in tags if any(k in t for k in ("1日", "土日", "平日", "時間", "午前", "午後"))][:2]) or "随時募集中"

            beginner = any("初心者" in t or "見学" in t for t in tags)
            one_day = ("1日" in tags) or (schedule_type == "dated")
            student_ok = ("学生" in title) or ("高校生" in title) or any("学生" in t for t in tags)

            ev = make_event(
                source="tvac",
                raw_id=raw_id,
                title=title,
                category=classify_category(title, " ".join(tags), org),
                schedule_type=schedule_type,
                start=start,
                end=end,
                schedule_text=schedule_text,
                time_known=has_clock_time(title),
                pref_hint=detect_pref(title) or "東京",
                locality="",
                venue=f"東京都内（{org}）" if org else "東京都内（詳細は公式サイト）",
                address=f"{title} {org}",
                url=f"https://www.tvac.or.jp/sagasu/{raw_id}",
                now=now,
                organizer=org,
                fee=0,
                fee_text="無料（詳細は公式）",
                beginner=beginner,
                one_day=one_day,
                student_ok=student_ok,
                tags=tags[:4],
                description=f"東京ボランティア・市民活動センター（ボラ市民ウェブ）掲載。主催：{org}" if org else "ボラ市民ウェブ掲載のボランティア募集",
            )
            if ev:
                results.append(ev)
        time.sleep(0.2)
    return results


# ---------------------------------------------------------------------------
# 7. 世田谷ボランティア協会（おたがいさま）
# ---------------------------------------------------------------------------
def fetch_otagaisama(now: dt.datetime) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for page in range(1, 3):
        url = "https://otagaisama.or.jp/volunteer" if page == 1 else f"https://otagaisama.or.jp/volunteer/page/{page}"
        body = fetch_text(url)
        if not body:
            break
        cards = re.findall(r'<a href="(https://otagaisama\.or\.jp/[^"]+)" class="post-item">(.*?)</a>', body, re.S)
        for ev_url, inner in cards:
            if ev_url in seen_urls or "status-badge--open" not in inner:
                continue
            seen_urls.add(ev_url)
            m_ttl = re.search(r'<div class="post-item__title">(.*?)</div>', inner, re.S)
            if not m_ttl:
                continue
            title = strip_html(m_ttl.group(1))
            attrs = [strip_html(x) for x in re.findall(r'<span class="attr-tag">(.*?)</span>', inner, re.S)]
            start, end = parse_japanese_date_range(title, now)
            if start and start < now - dt.timedelta(hours=1):
                continue

            raw_id = hashlib.md5(ev_url.encode()).hexdigest()[:10]
            ev = make_event(
                source="otagaisama",
                raw_id=raw_id,
                title=title,
                category=classify_category(title, " ".join(attrs), ""),
                schedule_type="dated" if start else "ongoing",
                start=start,
                end=end,
                schedule_text="募集中（詳細は公式サイト）" if not start else "",
                time_known=has_clock_time(title),
                pref_hint="東京",
                locality="世田谷",
                venue="東京都世田谷区周辺（詳細は公式サイト）",
                address=f"東京 世田谷 {title} {' '.join(attrs)}",
                url=ev_url,
                now=now,
                organizer="世田谷ボランティア協会 掲載団体",
                fee=0,
                fee_text="無料（詳細は公式）",
                beginner=True,
                one_day=bool(start),
                student_ok=True,
                tags=(["募集中"] + [a for a in attrs if a != "その他"])[:4],
                description="社会福祉法人世田谷ボランティア協会掲載の地域ボランティア募集",
            )
            if ev:
                results.append(ev)
        time.sleep(0.2)
    return results


# ---------------------------------------------------------------------------
# Deduplication, balancing & output
# ---------------------------------------------------------------------------
def dedupe_and_balance(all_events: list[dict[str, Any]], max_per_source_pref: int = 14) -> list[dict[str, Any]]:
    seen_url: set[str] = set()
    seen_sig: set[tuple[str, str, str]] = set()
    unique: list[dict[str, Any]] = []

    # Sort so dated upcoming events come first (earliest first), then ongoing
    all_events.sort(key=lambda e: (0 if e["scheduleType"] == "dated" else 1, e["start"] or "9999", e["source"], e["id"]))

    for ev in all_events:
        u = ev["url"]
        if u in seen_url:
            continue
        pref = ev["area"].split("・")[0]
        norm_title = re.sub(r"[\s【】「」『』()（）\[\]★☆♪♡♥✨!！?？~〜～・]", "", ev["title"])[:26]
        sig = (pref, (ev["start"] or "ongoing")[:16], norm_title)
        if sig in seen_sig:
            continue
        seen_url.add(u)
        seen_sig.add(sig)
        unique.append(ev)

    counts: dict[tuple[str, str], int] = {}
    balanced: list[dict[str, Any]] = []
    for ev in unique:
        pref = ev["area"].split("・")[0]
        key = (ev["source"], pref)
        c = counts.get(key, 0)
        if c >= max_per_source_pref:
            continue
        counts[key] = c + 1
        balanced.append(ev)

    balanced.sort(key=lambda e: (0 if e["scheduleType"] == "dated" else 1, e["start"] or "9999", e["id"]))
    return balanced


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch real volunteer opportunities from 7 Japanese sources.")
    parser.add_argument("--output", default="dist/data/events.json", help="Output JSON path")
    parser.add_argument("--min-events", type=int, default=80, help="Minimum events required to overwrite output")
    parser.add_argument("--max-per-source-pref", type=int, default=14, help="Max events per (source, prefecture)")
    args = parser.parse_args()

    now = dt.datetime.now(JST)
    fetchers = [
        ("activo", fetch_activo),
        ("vokatsu", fetch_vokatsu),
        ("greenbird", fetch_greenbird),
        ("kokuchpro", fetch_kokuchpro),
        ("tunagate", fetch_tunagate),
        ("tvac", fetch_tvac),
        ("otagaisama", fetch_otagaisama),
    ]

    all_events: list[dict[str, Any]] = []
    raw_counts: dict[str, int] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(fetchers)) as pool:
        future_map = {pool.submit(fn, now): name for name, fn in fetchers}
        for fut in concurrent.futures.as_completed(future_map):
            name = future_map[fut]
            try:
                evs = fut.result()
                raw_counts[name] = len(evs)
                all_events.extend(evs)
                print(f"[ok] {name}: {len(evs)} events fetched", file=sys.stderr)
            except Exception as exc:
                raw_counts[name] = 0
                print(f"[warn] {name}: failed ({exc})", file=sys.stderr)

    events = dedupe_and_balance(all_events, max_per_source_pref=args.max_per_source_pref)

    source_counts: dict[str, int] = {}
    pref_set: set[str] = set()
    dated_count = 0
    for ev in events:
        source_counts[ev["source"]] = source_counts.get(ev["source"], 0) + 1
        pref_set.add(ev["area"].split("・")[0])
        if ev["scheduleType"] == "dated":
            dated_count += 1

    active_sources = sum(1 for c in source_counts.values() if c > 0)
    print(
        f"[summary] kept {len(events)} events ({dated_count} dated, {len(events) - dated_count} ongoing) "
        f"across {len(pref_set)} prefectures from {active_sources}/{len(fetchers)} sources (raw={len(all_events)})",
        file=sys.stderr,
    )
    for sid, meta in SOURCE_META.items():
        print(f"  - {meta['name']} ({sid}): {source_counts.get(sid, 0)} (raw {raw_counts.get(sid, 0)})", file=sys.stderr)

    if len(events) < args.min_events or active_sources < 3:
        print(
            f"[error] too few events ({len(events)}) or active sources ({active_sources}); keeping existing file.",
            file=sys.stderr,
        )
        return 1

    sources_summary = [
        {
            "id": meta["id"],
            "name": meta["name"],
            "url": meta["url"],
            "count": source_counts.get(sid, 0),
        }
        for sid, meta in SOURCE_META.items()
        if source_counts.get(sid, 0) > 0
    ]

    payload = {
        "sample": False,
        "updated": now.isoformat(timespec="seconds"),
        "sources": sources_summary,
        "events": events,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp_path.replace(out_path)
    print(f"[done] wrote {out_path} ({out_path.stat().st_size:,} bytes)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
