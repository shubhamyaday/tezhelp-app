"""Every string the partner and crew app marks for translation must exist in both dictionaries, with the same {placeholders}."""
import json, re
from pathlib import Path

FE = Path(__file__).resolve().parents[2] / "frontend"
FILES = ["app/partner/index.tsx", "app/partner/job/[id].tsx", "app/partner/lead/[id].tsx", "src/components/Partner.tsx",
         "src/components/PartnerEarnings.tsx", "src/components/VendorHome.tsx", "src/components/CrewTab.tsx", "src/components/LanguageSwitch.tsx",
         "src/components/VendorCalendar.tsx", "src/components/MessageThread.tsx"]
CALL = re.compile(r'\b(?:t|tr|mark)\(\s*"((?:[^"\\]|\\.)*)"')
PH = lambda s: sorted(re.findall(r"\{\w+\}", s))


def keys():
    out = set()
    for f in FILES:
        for m in CALL.finditer((FE / f).read_text()):
            out.add(json.loads('"' + m.group(1) + '"'))
    return out


def load(name):
    return json.loads((FE / "src/i18n" / name).read_text())


def test_every_string_is_translated_in_both_languages():
    k = keys()
    assert len(k) > 200
    for name in ("hi.json", "hinglish.json"):
        d = load(name)
        assert [x for x in sorted(k) if not d.get(x)] == [], name


def test_placeholders_match_and_nothing_is_stale():
    k = keys()
    for name in ("hi.json", "hinglish.json"):
        d = load(name)
        assert [x for x in d if x not in k] == [], f"{name} has entries nothing uses"
        assert [x for x in d if PH(x) != PH(d[x])] == [], name


def test_hindi_is_in_devanagari_and_hinglish_is_not():
    hi, hg = load("hi.json"), load("hinglish.json")
    dev = re.compile(r"[ऀ-ॿ]")
    assert sum(1 for v in hi.values() if dev.search(v)) > 0.9 * len(hi)
    assert not [v for v in hg.values() if dev.search(v)]
