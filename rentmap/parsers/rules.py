import re
from datetime import datetime, timedelta
from functools import lru_cache

from ..scraper.timeparse import MONTHS
from .cities import ALIASES, districts_for
from .langs import LANGS
from .lexicon import Lexicon, _alt, _split, currency_limits, fold, lexicon_for, parse_amount

NIGHTLY = re.compile(r"^\s*(?:/|per\s+|a\s+|za\s+|pro\s+|par\s+|por\s+)?(?:night|noc|nuit|noche|notte|nacht|noite|ночь|ніч|сутки|day|den|jour|dia|tag)(?!\w)")
WEEKLY = re.compile(r"^\s*(?:/|per\s+|a\s+)?(?:week|wk|pw|woche|semaine|semana|settimana|tydzien|tyzden|тиждень|неделю|неделя|vecka|uge|uke|viikko)(?!\w)")


def _line(text: str, pos: int) -> str:
    a = text.rfind("\n", 0, pos) + 1
    b = text.find("\n", pos)
    return re.sub(r"\s+", " ", text[a:b if b != -1 else len(text)]).strip()[:120]


def parse_price(text: str, lex: Lexicon):
    n = fold(text)
    fallback_cur = lex.currencies[0]

    if (m := lex.equals_total.search(n)):
        code, tm = lex.resolve_currency(m["t"])
        v = parse_amount(m["n"]) * tm
        if v >= currency_limits(code)["rent_min"]:
            return v, code, _line(text, m.start()), False

    if (m := lex.plus_util.search(n)):
        any_tok = lex.money.search(n)
        code = lex.resolve_currency(any_tok.group("t1") or any_tok.group("t2"))[0] if any_tok else fallback_cur
        rent, en = float(m["rent"]), float(m["en"])
        lim = currency_limits(code)
        if lim["rent_min"] <= rent <= lim["rent_max"]:
            return rent + en, code, _line(text, m.start()), False

    rent = en = None
    rent_pos = rent_end = 0
    code, explicit = None, None
    for m in lex.money.finditer(n):
        tok = m.group("t1") or m.group("t2")
        c, tm = lex.resolve_currency(tok)
        val = parse_amount(m.group("n1") or m.group("n2")) * tm
        before = n[max(0, m.start() - 40):m.start()].split("\n")[-1]
        after = n[m.end():m.end() + 25].split("\n")[0]
        if NIGHTLY.search(after):
            continue
        if WEEKLY.search(after):
            val = val * 52 / 12
        lim = currency_limits(c)
        if lex.exclude_before.search(before) or lex.exclude_after.search(after):
            continue
        if lex.explicit_total_before.search(before[-20:]) and rent is not None and lim["rent_min"] <= val <= lim["rent_max"]:
            explicit = (val, c)
            continue
        label_of_next = re.match(rf"^\s*(?:{lex.util_alt})\W{{0,4}}\d", after)
        status = lex.util_status.search(after)
        if lex.energy_before.search(before) or (lex.energy_after.search(after) and not label_of_next and not status):
            if en is None and lim["util_min"] <= val <= lim["util_max"]:
                en = val
            continue
        if rent is None and lim["rent_min"] <= val <= lim["rent_max"]:
            rent, rent_pos, rent_end, code = val, m.start(), m.end(), c
    if rent is None and explicit is None:
        return None, None, None, False
    ptext = _line(text, rent_pos)
    if explicit is not None:
        return explicit[0], explicit[1], ptext, False
    win = n[rent_pos:rent_end + 60].split("\n")[0]
    inc_near, exc_near = lex.included.search(win), lex.not_included.search(win)
    if exc_near and not inc_near:
        included = False
    elif inc_near:
        included = True
    else:
        included = bool(lex.included.search(n)) and not lex.not_included.search(n)
    if included:
        return rent, code, ptext, False
    if en is not None:
        return rent + en, code, ptext, False
    if not re.search(lex.util_alt, n):
        return rent, code, ptext, False
    return rent, code, ptext, True


ROOM_PLUS = re.compile(r"(?<![\d,.])(\d)\s*\+\s*(?:kk|1|0)(?!\d)")
ROOM_T = re.compile(r"(?<!\w)t(\d)(?!\w)")
AREA = re.compile(r"(?<![\d,.])(\d{2,4}(?:[.,]\d{1,2})?)\s*(?P<u>m\s*[²2]|m2|㎡|sqm|sq\.?\s*m\b|qm|кв\.?\s*м|м[²2]|平米|平方米|평|sq\.?\s*ft|ft[²2]|sqft|square\s+feet|mkv)")


@lru_cache(maxsize=64)
def _rooms_re(lex: Lexicon):
    parts = []
    for l in lex.langs:
        parts += _alt(_split(LANGS[l].get("rooms")), bool(LANGS[l].get("nb")))
    alt = "|".join(sorted(set(parts), key=len, reverse=True)) or r"(?!x)x"
    return re.compile(rf"(?<![\d,.])(\d(?:[,.]5)?)\s*[-\s]?\s*(?:[xх]\s*[-\s]?\s*)?(?:{alt})")


def parse_type(text: str, lex: Lexicon):
    n = fold(text)
    parts = []
    count = None
    if (m := _rooms_re(lex).search(n)):
        count = m.group(1)
    elif (m := ROOM_PLUS.search(n)):
        count = m.group(1)
    elif "pt" in lex.langs and (m := ROOM_T.search(n)):
        count = m.group(1)
    elif lex.alias_re and (m := lex.alias_re.search(n)):
        count = lex.alias.get(fold(m.group(0)))
    if count:
        c = count.replace(".", ",")
        parts.append(f"{c} room" + ("" if c == "1" else "s"))
    elif lex.studio.search(n):
        parts.append("Studio")
    if (m := AREA.search(n)):
        u = m["u"]
        unit = "sq ft" if ("ft" in u or "feet" in u) else "pyeong" if u == "평" else "m²"
        parts.append(f"{m.group(1).replace('.', ',')} {unit}")
    return ", ".join(parts) or None


DATE = re.compile(r"(?<![\d.,/-])(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?(?![\d])")
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


@lru_cache(maxsize=1)
def _month_res():
    names = "|".join(sorted((re.escape(fold(k)) for k in MONTHS), key=len, reverse=True))
    dmy = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\.?\s+(?P<m>{names})\.?(?:\s+(\d{{4}}))?(?!\w)")
    mdy = re.compile(rf"(?<!\w)(?P<m>{names})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?(?!\d)")
    return dmy, mdy, {fold(k): v for k, v in MONTHS.items()}


def _iso(y, mo, d, now=None):
    now = now or datetime.now()
    try:
        if y is None:
            y = now.year
            if datetime(y, mo, d) < now - timedelta(days=30):
                y += 1
        else:
            y = y + 2000 if y < 100 else y
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def parse_available(text: str, lex: Lexicon):
    n = fold(text)

    def ctx(pos):
        return bool(lex.avail.search(n[max(0, pos - 22):pos]))

    if (m := ISO_DATE.search(n)):
        if (r := _iso(int(m[1]), int(m[2]), int(m[3]))):
            return r
    for m in DATE.finditer(n):
        d, mo, y = int(m[1]), int(m[2]), m[3]
        if not (1 <= d <= 31 and 1 <= mo <= 12) or not (y or ctx(m.start())):
            continue
        if (r := _iso(int(y) if y else None, mo, d)):
            return r
    dmy, mdy, months = _month_res()
    for m in dmy.finditer(n):
        if m[3] or ctx(m.start()):
            if (r := _iso(int(m[3]) if m[3] else None, months[m["m"]], int(m[1]))):
                return r
    for m in mdy.finditer(n):
        if m[3] or ctx(m.start()):
            if (r := _iso(int(m[3]) if m[3] else None, months[m["m"]], int(m[2]))):
                return r
    if lex.imm.search(n):
        return "immediately"
    return None


def parse_note(text: str, lex: Lexicon, currency: str = "EUR"):
    n = fold(text)
    notes = []
    if lex.noagency.search(n):
        notes.append("No agency")
    if (m := re.search(rf"(?:{lex.deposit})\W{{0,4}}(?P<n>{lex.num})\s*(?P<t>{lex.tok})?", n)):
        amount = parse_amount(m["n"])
        if amount >= 50:
            code = lex.resolve_currency(m["t"])[0] if m["t"] else currency
            notes.append(f"Deposit {amount:,.0f} {code}".replace(",", " "))
    for label, rx in lex.features:
        if rx.search(n):
            notes.append(label)
    return ", ".join(dict.fromkeys(notes)) or None


KEEP_KEYWORD = {"rue", "calle", "via", "rua", "strada", "avenue", "avenida", "boulevard", "plaza", "piazza", "viale",
                "corso", "place", "chemin", "paseo", "carrer", "largo", "praca", "plac", "platz"}
CONNECTORS = {"de", "la", "le", "les", "del", "della", "dei", "di", "da", "do", "dos", "das", "du", "des", "von", "van",
              "der", "den", "el", "al", "y", "e", "a", "of", "the", "am", "an", "zur", "zum"}
WORD = r"[^\W\d_][\w'’\-]*\.?"
NUMBER = r"\d{1,4}[A-Za-z]?(?:[/-]\d{1,4}[A-Za-z]?)?"
NAME_AFTER = re.compile(rf"[ \t]*(?P<name>{WORD}(?:[ \t]+{WORD}){{0,3}})(?:[ \t]*,?[ \t]*(?:(?:no|nr|№|#|numero|num)\.?\s*)?(?P<no>{NUMBER}))?")
NAME_NUMBER = re.compile(rf"(?P<street>(?:{WORD}[ \t]+){{0,2}}[^\W\d_][\w'’\-]{{2,}}\.?)[ \t]+(?P<no>{NUMBER})(?!\d)")
CJK = re.compile(r"[一-鿿぀-ヿ가-힯]{2,12}(?:路|街|大道|道|巷|弄|区|區|丁目|番地|로|길|동)\s*\d{0,5}[号號番]?")


def _cap(tok: str) -> bool:
    return tok[:1].isupper()


def _clean_name(tokens, lex):
    out = []
    for i, t in enumerate(tokens):
        f = fold(t.rstrip(".")).strip("'’")
        if f in lex.stop:
            break
        if i > 0 and not _cap(t) and f not in CONNECTORS:
            break
        out.append(t)
    return out


def find_district(text: str, city: str):
    districts = districts_for(city)
    if not districts:
        return None
    n = fold(text)
    low = text.lower()
    for alias, canon in ALIASES.items():
        if alias in low:
            return canon
    best = None
    for d in districts:
        if fold(d) in n and (best is None or len(d) > len(best)):
            best = d
    return best


def _street_prefixed(text, n, lex):
    if not lex.st_pre:
        return None
    for m in re.finditer(rf"(?:{lex.st_pre})\s*", n):
        kw = text[m.start():m.end()].strip()
        am = NAME_AFTER.match(text, m.end())
        if not am:
            continue
        tokens = am["name"].split()
        name = _clean_name(tokens, lex)
        if not name:
            continue
        no = am["no"]
        if name[-1].endswith(".") and len(name) == len(tokens):
            name[-1] = name[-1].rstrip(".")
            no = None
        street = " ".join(name) + (f" {no}" if no else "")
        if fold(kw).rstrip(".") in KEEP_KEYWORD:
            street = f"{kw} {street}"
        return street
    return None


def _street_suffixed(text, n, lex):
    if not lex.st_post:
        return None
    for m in re.finditer(rf"(?:{lex.st_post})", n):
        if m.start() == 0:
            continue
        before = text[:m.start()]
        bm = re.search(rf"(?:(?P<pn>\d{{1,5}}[A-Za-z]?)[ \t]+)?(?P<name>(?:{WORD}[ \t]+){{1,3}})$", before)
        if not bm:
            continue
        keep = []
        for t in reversed(bm["name"].split()):
            if _cap(t) or fold(t) in CONNECTORS:
                keep.insert(0, t)
            else:
                break
        while keep and fold(keep[0]) in CONNECTORS:
            keep.pop(0)
        if not keep or fold(keep[-1].rstrip(".")) in lex.stop:
            continue
        kw = text[m.start():m.end()]
        if bm["pn"]:
            return f"{bm['pn']} " + " ".join(keep) + f" {kw}"
        after = re.match(rf"[ \t]*,?[ \t]*(?P<no>{NUMBER})(?!\d)", text[m.end():])
        return " ".join(keep) + f" {kw}" + (f" {after['no']}" if after else "")
    return None


def _label_value(text, n, lex):
    if (m := re.search(r"📍\s*(?P<v>[^\n]{3,90})", text)):
        v = m["v"]
    elif (lm := re.search(rf"(?:{lex.addr_label})\s*[:：\-–]\s*", n)):
        v = text[lm.end():].split("\n")[0][:90]
    else:
        return None
    v = re.split(r"[,(;|•]| – | - ", v)[0].strip(" .:：")
    if len(v) < 3 or re.fullmatch(r"[\d\s€$£.,]+", v):
        return None
    return v


def _name_number(text, lex):
    for m in NAME_NUMBER.finditer(text):
        toks = m["street"].split()
        while toks and not _cap(toks[0]):
            toks.pop(0)
        while toks and fold(toks[0].rstrip(".")) in CONNECTORS:
            toks.pop(0)
        if not toks:
            continue
        if fold(toks[0].rstrip(".")) in lex.stop or not _cap(toks[0]):
            continue
        if toks[-1].endswith("."):
            return " ".join(toks).rstrip(".")
        tail = fold(text[m.end():m.end() + 10])
        if re.match(rf"\s*(?:{lex.tok})|\s*[+=%]|\s*(?:m\s*[²2]|m2|sqm|㎡)", tail):
            continue
        return " ".join(toks) + f" {m['no']}"
    return None


def parse_address(text: str, lex: Lexicon, city: str):
    n = fold(text)
    district = find_district(text, city)
    street = (_street_prefixed(text, n, lex) or _street_suffixed(text, n, lex) or _label_value(text, n, lex)
              or _name_number(text, lex))
    if not street and any(l in lex.langs for l in ("zh", "ja", "ko")):
        if (m := CJK.search(text)):
            street = m.group(0)
    if street and district and fold(district) in fold(street):
        street = re.sub(re.escape(district), "", street, flags=re.I).strip(" ,-–") or None
    return ", ".join(x for x in (street, district) if x) or None, district


PLACE_PREP = re.compile(r"(?:^|[\s,.(])(?:в|во|у|на|біля|около|возле|рядом с|поруч з|район|р-н|м\.|in|à|a|au|aux|près de|pres de|near|nearby|sur)\s+(?P<n>[^\W\d_][\w'’\-]*(?:\s+[^\W\d_][\w'’\-]*)?)", re.I)
ALLCAPS = re.compile(r"\b[^\W\d_a-zа-яіїєґ][^\W\d_a-zа-яіїєґ\-]{3,}\b")


MIDCAP = re.compile(r"(?<![\n:•📍])(?<=[a-zа-яіїєґ,.)])[ \t]+([^\W\d_a-zа-яіїєґ][^\W\d_]{2,}(?:-[^\W\d_]+)*)(?=[\s,.;!)]|$)")


def place_hints(text: str, lex: Lexicon, limit: int = 3) -> list:
    """Names of towns or areas mentioned in the text, for posts that give no street. Best guesses, most likely first."""
    text = re.sub(r"(\w)\s+-(?=\w)", r"\1-", text)
    out = []

    def add(raw):
        name = raw.strip(" .,-–()")
        words = [w for w in name.split() if _cap(w) or w.isupper()]
        name = " ".join(words[:2])
        f = fold(name)
        if len(name) < 4 or f in lex.stop or lex.rent.search(f) or lex.offer.search(f) or lex.seek.search(f) \
                or lex.sale.search(f) or lex.studio.search(f) or f in (h[1] for h in out):
            return
        out.append((name, f))

    for m in PLACE_PREP.finditer(text):
        n = m["n"]
        if _cap(n):
            add(n)
    caps = [m.group(0) for m in ALLCAPS.finditer(text)]
    for w in sorted(caps, key=lambda w: "-" not in w):
        add(w.title())
    for m in MIDCAP.finditer(text):
        if len(m.group(1)) >= 5:
            add(m.group(1))
    return [h[0] for h in out[:limit]]


PERSON = r"(?:жінк\w*|дівчин\w*|хлопц\w*|чолов\w*|людин\w*|сусід\w*|студент\w*|женщин\w*|девушк\w*|парн\w*|мужчин\w*|человек\w*|соседк\w*|соседа|femme|fille|garcon|personne)"
ROOMMATE_OFFER = re.compile(rf"\b{PERSON}\b[^.!?\n]{{0,60}}\b(?:п.дселен\w*|подселен\w*|colocataire|colocation)|\b(?:п.дселен\w*|подселен\w*)\b[^.!?\n]{{0,30}}\b{PERSON}\b|\b(?:п.дселю|подселю)\b")
FREE_UNIT = re.compile(r"\b(?:в.льн\w+|свободн\w+|є|есть)\s+(?:\w+\s+)?(?:к.мнат\w*|комнат\w*|студ.\w*|квартир\w*|житл\w*|жиль\w*|chambre\w*|studio\w*)")
FLAT_NOUN = re.compile(r"\b(?:квартир\w*|к.мнат\w*|комнат\w*|студ.\w*|будинок|будинк\w*|дом\b|appartement\w*|chambre\w*|studio\w*|logement\w*|maison)")


def is_offer(text: str, lex: Lexicon) -> bool:
    n = fold(text)
    head = n[:220]
    if ROOMMATE_OFFER.search(n):
        return True
    _p, _c, _pt, _ = parse_price(text, lex)
    if _pt is not None and FREE_UNIT.search(head + " " + n[:600]) and not lex.seek.search(head[:60]):
        return True
    sk, of = lex.seek.search(head), lex.offer.search(head)
    if sk and (not of or sk.start() < of.start()):
        return False
    if lex.sale.search(n) and not lex.rent.search(n):
        return False
    _, _, ptext, _ = parse_price(text, lex)
    has_unit = bool(_rooms_re(lex).search(n) or lex.studio.search(n) or ROOM_PLUS.search(n)
                    or (lex.alias_re and lex.alias_re.search(n)))
    if not lex.rent.search(n):
        return ptext is not None and has_unit
    return ptext is not None or has_unit or bool(FLAT_NOUN.search(n))


def parse_post(text: str, city: str = "", country: str = "", languages: str = "auto", lex: Lexicon = None):
    text = (text or "").strip()
    lex = lex or lexicon_for(country, languages)
    if len(text) < 25 or not is_offer(text, lex):
        return None
    total, currency, ptext, partial = parse_price(text, lex)
    address, district = parse_address(text, lex, city)
    hints = place_hints(text, lex)
    cur = currency or lex.currencies[0]
    return {
        "address": address, "district": district, "type": parse_type(text, lex), "total": total,
        "currency": cur, "price_text": ptext, "price_partial": partial,
        "available_from": parse_available(text, lex), "note": parse_note(text, lex, cur),
        "place_hints": hints,
    }
