"""Regional VEXA reference policy. Never issues individual tariff approvals."""
from functools import lru_cache
from pathlib import Path
import json
from datetime import datetime, timezone

TARIFF_KEYS = ("economy", "comfort", "comfort_plus", "child", "business", "premier", "elite", "ultima_xl", "minivan")

def normalize(value):
    return " ".join(value.split()).casefold().replace("lada (ваз) ", "lada ")

@lru_cache(maxsize=2)
def reference_index(scope="russia"):
    data = reference_catalog(scope)
    index = {}
    for row in data["items"]:
        for name in [row["make"] + " " + row["model"], *row.get("aliases", [])]:
            key = normalize(name)
            if key in index and index[key] != row:
                raise ValueError("Ambiguous vehicle alias: " + key)
            index[key] = row
    return index

def assess_reference(make, model, year, scope="russia"):
    """Returns a status for each class. Unknown is not a rejection; conditions never auto-pass."""
    if type(year) is not int or not 1900 <= year <= datetime.now(timezone.utc).year + 1:
        raise ValueError("Invalid manufacture year")
    data = reference_catalog(scope)
    row = reference_index(scope).get(normalize(make + " " + model))
    results = {}
    for key in TARIFF_KEYS:
        rule = (row or {}).get("reference_conditional", {}).get(key)
        minimum = (row or {}).get("reference_min_year", {}).get(key)
        note = (row or {}).get("reference_notes", {}).get(key)
        if rule:
            minimum = rule["min_year"]
            status = "too_old" if year < minimum else "conditional"
        elif minimum is not None:
            status = "year_match" if year >= minimum else "too_old"
        elif key in (row or {}).get("reference_not_listed", []):
            status = "not_listed"
        else:
            group = next((g for g in data.get("group_rules", {}).get(key, []) if normalize(g["make"]) == normalize(make) or (normalize(g["make"]) == "lada" and normalize(make) == "lada (ваз)")), None)
            status = "not_listed" if group else "unknown"
            if group: note = group["source_name"] + ": " + group["requirement"]
        results[key] = {"status": status, "min_year": minimum, "note": note}
        if key == "child" and status == "year_match":
            results[key]["note"] = ((note + " ") if note else "") + "Требуется отдельная проверка детского кресла и оснащения."
    return {"scope": scope, "country": "RU", "found": row is not None, "reference_only": True, "tariffs": results}


@lru_cache(maxsize=2)
def reference_catalog(scope="russia"):
    if scope not in ("moscow", "russia"):
        raise ValueError("Invalid catalogue scope")
    name = "vehicle_catalog.json" if scope == "moscow" else "vehicle_catalog_russia.json"
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))

# City codes are deployment-defined. Exact names of Moscow-region cities serve as a
# convenience; explicit audited city configuration is authoritative for ambiguous names.
MO_NAMES = frozenset("балашиха|бронницы|верея|видное|волоколамск|воскресенск|высоковск|голицыно|дедовск|дзержинский|дмитров|долгопрудный|домодедово|дрезна|дубна|егорьевск|жуковский|зарайск|звенигород|ивантеевка|истра|каширa|кашира|клин|коломна|королёв|королев|котельники|красноармейск|красногорск|краснозаводск|краснознаменск|кубинка|куровское|ликино-дулёво|ликино-дулево|лобня|лосино-петровский|луховицы|лыткарино|люберцы|можайск|мытищи|наро-фоминск|ногинск|одинцово|озёры|озеры|орехово-зуево|павловский посад|пересвет|подольск|протвино|пушкино|пущино|раменское|реутов|рошаль|руза|сергиев посад|серпухов|солнечногорск|старая купавна|ступино|талдом|фрязино|химки|хотьково|черноголовка|чехов|шатура|щёлково|щелково|электрогорск|электросталь|электроугли|яхрома|оболенск|селятино|томилино|нахабино|малаховка|монино|софрино".split("|"))

LO_NAMES = frozenset("бокситогорск|волосово|волхов|всеволожск|выборг|высоцк|гатчина|ивангород|каменногорск|кингисепп|кириши|кировск ленинградская область|коммунар|лодейное поле|ломоносов|луга|любань|мурино|никольское|новая ладога|отрадное ленинградская область|пикалёво|пикалево|подпорожье|приморск ленинградская область|приозерск|светогорск|сертолово|сланцы|сосновый бор|сясьстрой|тихвин|тосно|шлиссельбург|кудрово|колпино|кронштадт|петергоф|павловск санкт-петербург|пушкин|сестрорецк|зеленогорск санкт-петербург|красное село".split("|"))

def city_scope(code, name, override=None):
    if override in ("moscow", "russia"): return override
    c = normalize(code or ""); n = normalize(name or "")
    if c in ("moscow", "moskva", "msk", "moscow-oblast", "moskovskaya-oblast") or n in ("москва", "московская область", "москва и московская область") or n in MO_NAMES:
        return "moscow"
    if c.startswith(("spb-", "leningrad-oblast-", "moscow-oblast-")) or n.endswith((", ленинградская область", ", московская область", ", санкт-петербург")): return "moscow"
    if c in ("spb", "saint-petersburg", "st-petersburg", "sankt-peterburg", "leningrad-oblast", "leningradskaya-oblast") or n in ("санкт-петербург", "санкт петербург", "ленинградская область") or n in LO_NAMES:
        return "moscow"
    return "russia"
