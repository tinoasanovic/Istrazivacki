"""Lazni podaci za lokalni razvoj dashboarda (SQLite, bez Oracla i MQTT-a).

Koristi ISTE tablice kao pravi sustav (logdb.py), pa se isti kod kasnije moze
usmjeriti na Oracle bez izmjena u upitima.

Pokretanje:  python make_fake_db.py            -> stvara fake.db
             python dash_display.py -f fake.db -> pokrece dashboard
"""
import json
import pathlib
import random
import datetime

from logdb import *   # Base, Test, Supermodule, RunKey, RunInfo, Entry, ...

DB_FILE = pathlib.Path("fake.db")
random.seed(3)

TESTS = ["configuremlpgbt", "configureslpgbts", "resetvfes", "aligndtus",
         "optimizevrefs", "optimizepedestals", "launchprbstest"]


# ---- generatori rezultata, oblik kao u pravim porukama (msg.json / msggen.py) ----
def result_for(test, good):
    """Vrati (rezultat, stvarno_dobar). Oblici rezultata razlikuju se po testu."""
    if test == "configuremlpgbt":
        return "", True                                     # prazan niz = nema greske
    if test == "configureslpgbts":
        st = 19 if good else random.choice([0, 3, 7])      # 19 = ispravan status
        return {"1": {"slave1_status": st, "slave2_status": 19,
                      "slave3_status": 19 if good else 7}}, good
    if test == "resetvfes":
        return {"1": "success" if good else "fail"}, good
    if test == "aligndtus":
        return {"1": [0] * 25 if good else [0] * 20 + [3, 5, 0, 0, 1]}, good
    if test == "optimizevrefs":
        return {"1": [9] * 25 if good else [9] * 22 + [0, 0, 15]}, good
    if test == "optimizepedestals":
        return {"1": {"mean": 200.1 if good else 340.7, "rms": 1.2 if good else 9.8}}, good
    if test == "launchprbstest":
        return {"1": {"errors": 0 if good else random.randint(5, 400), "bits": 10**9}}, good
    return "", True


def main():
    if DB_FILE.exists():
        DB_FILE.unlink()
    engine = create_engine(f"sqlite:///{DB_FILE.absolute()}",
                           connect_args={"autocommit": True})
    Base.metadata.create_all(engine)

    with Session(engine) as s:
        for i in range(1, 4):
            s.add(Supermodule(id=i, construction_id=i))
        tests = {}
        for i, name in enumerate(TESTS, start=1):
            t = Test(id=i, name=name, description=f"Opis testa {name}")
            s.add(t)
            tests[name] = t
        s.add(RunKey(run_key_id=1, tag="fake_key", sequence="seq",
                     id_daq_config=1, db_time=datetime.datetime.now()))
        s.flush()

        t0 = datetime.datetime.now() - datetime.timedelta(days=2)
        entry_count = 0
        for k, run in enumerate(range(340, 352)):            # 12 runova
            start = t0 + datetime.timedelta(hours=4 * k)
            s.add(RunInfo(run_number=run, run_key_id=1, id_daq_config=1,
                          sm=f"SM{(k % 3) + 1}", location="p5",
                          starttime=start, endtime=start + datetime.timedelta(hours=1)))
            s.flush()
            # scenarij po runu: koliko testova je odradjeno i koliko je losih
            n_done = random.choice([7, 7, 7, 5, 4, 2])
            done = TESTS[:n_done]                              # ostali = NEODRADJENI
            for j, name in enumerate(done):
                good = random.random() > 0.25                  # ~25 % losih
                res, _ = result_for(name, good)
                s.add(Entry(test_id=tests[name].id, run_number=run, func_name=name,
                            result=json.dumps(res),
                            test_timestamp=int((start + datetime.timedelta(minutes=5 * j)).timestamp())))
                entry_count += 1
        s.commit()
    print(f"Napravljen {DB_FILE} : 12 runova, {len(TESTS)} testova u katalogu, {entry_count} unosa")


if __name__ == "__main__":
    main()
