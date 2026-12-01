"""Korak 1: logika statusa test-po-runu (dobar / los / neodraden).

Cista Python logika, bez Dasha, da se moze testirati u terminalu.
PRAVILA DOBAR/LOS SU PRIVREMENA (pretpostavke) - pravila mora potvrditi mentor.
"""
import json

GOOD, BAD, MISSING = "good", "bad", "missing"


def parse(raw):
    """Rezultat je u bazi spremljen kao JSON tekst; vrati Python objekt."""
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


# ---- pravila po testu: primaju parsirani rezultat i vracaju LISTU RAZLOGA (prazna lista = dobar) ----
# PRIVREMENO: svaki uvjet i svaki prag ovdje mora potvrditi mentor.
def _configureslpgbts(r):
    return [f"slot {slot}: {k} = {v} (ocekivano 19)"
            for slot, t in r.items() for k, v in t.items() if k.endswith("_status") and v != 19]

def _resetvfes(r):
    return [f"slot {slot}: {v} (ocekivano success)" for slot, v in r.items() if v != "success"]

def _aligndtus(r):
    return [f"slot {slot}: kanal {i} = {v} (ocekivano 0)"
            for slot, lst in r.items() for i, v in enumerate(lst) if v != 0]

def _optimizevrefs(r):
    return [f"slot {slot}: kanal {i} = {v} (rubna vrijednost 0 ili 15)"
            for slot, lst in r.items() for i, v in enumerate(lst) if v in (0, 15)]

def _optimizepedestals(r):
    return [f"slot {slot}: rms = {t['rms']} (prag < 5)" for slot, t in r.items() if t["rms"] >= 5]

def _launchprbstest(r):
    return [f"slot {slot}: {t['errors']} gresaka (ocekivano 0)" for slot, t in r.items() if t["errors"] != 0]

RULES = {
    "configuremlpgbt":   lambda r: [],                      # prazan rezultat = nema greske
    "configureslpgbts":  _configureslpgbts,
    "resetvfes":         _resetvfes,
    "aligndtus":         _aligndtus,
    "optimizevrefs":     _optimizevrefs,
    "optimizepedestals": _optimizepedestals,
    "launchprbstest":    _launchprbstest,
}
DEFAULT_RULE = lambda r: []          # nepoznat test: ima unos -> smatraj dobrim (PROMIJENITI)


def entry_check(test_name, raw_result):
    """Vrati (status, razlozi) za jedan unos. Neocekivan oblik rezultata = BAD s opisom greske."""
    rule = RULES.get(test_name, DEFAULT_RULE)
    try:
        reasons = rule(parse(raw_result))
    except Exception as exc:
        return BAD, [f"neocekivan oblik rezultata ({type(exc).__name__}: {exc})"]
    return (BAD, reasons) if reasons else (GOOD, [])


def entry_status(test_name, raw_result):
    """Samo status jednog unosa (GOOD / BAD)."""
    return entry_check(test_name, raw_result)[0]


def run_status(matrix_row):
    """Ukupni status runa: BAD ako je ijedan test BAD; INCOMPLETE ako nema BAD ali neki test nije odradjen; inace OK."""
    vals = list(matrix_row.values())
    if BAD in vals:
        return "BAD"
    if MISSING in vals:
        return "INCOMPLETE"
    return "OK"


def run_summary(matrix_row):
    """matrix_row: {test: status} jednog runa -> (ok, bad, missing) imena testova po skupinama."""
    return ([t for t, s in matrix_row.items() if s == GOOD],
            [t for t, s in matrix_row.items() if s == BAD],
            [t for t, s in matrix_row.items() if s == MISSING])


def build_matrix(entries, test_names, run_numbers):
    """Vrati {run: {test: status}}.
    entries: lista rjecnika s kljucevima run_number, test_name, results.
    Test bez ijednog unosa za taj run = MISSING. Vise unosa: dovoljan je jedan los -> BAD."""
    matrix = {run: {t: MISSING for t in test_names} for run in run_numbers}
    for e in entries:
        run, test = e["run_number"], e["test_name"]
        if run not in matrix or test not in matrix[run]:
            continue
        s = entry_status(test, e["results"])
        if matrix[run][test] == MISSING or s == BAD:
            matrix[run][test] = s
    return matrix


if __name__ == "__main__":
    from logdb import *          # Session, select, create_engine, Test, RunInfo, Entry
    engine = create_engine("sqlite:///fake.db")
    with Session(engine) as s:
        tests = [t.name for t in s.execute(select(Test).order_by(Test.id)).scalars()]
        runs = [r.run_number for r in s.execute(select(RunInfo).order_by(RunInfo.run_number)).scalars()]
        entries = [{"run_number": e.run_number, "test_name": e.test.name, "results": e.result}
                   for e in s.execute(select(Entry)).scalars()]
    matrix = build_matrix(entries, tests, runs)
    sym = {GOOD: "OK ", BAD: "BAD", MISSING: " - "}
    print("run  " + " ".join(f"{t[:9]:>9}" for t in tests))
    for run in runs:
        print(f"{run}  " + " ".join(f"{sym[matrix[run][t]]:>9}" for t in tests))
    flat = [v for r in matrix.values() for v in r.values()]
    print({k: flat.count(k) for k in (GOOD, BAD, MISSING)})