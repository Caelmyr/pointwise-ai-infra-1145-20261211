from paritydock.api import invoke


def routine(dock, run="shadow"):
    rows = [dict(id=f"{bank}{n}", bank=bank, tick=n, payload=f"{n:02x}{ord(bank):02x}")
            for bank in ("a", "b") for n in range(3)]
    invoke(dock, "open", dict(run=run, start=0, stop=4))
    invoke(dock, "slots", dict(run=run, part="p", rows=rows))
    invoke(dock, "capture-marks", dict(run=run, rows=[dict(id="b2", bank="b", tick=2)]))
    invoke(dock, "seal", dict(run=run))
    return rows


def stage(dock, ticket="plan", load="rack", bank=None):
    combined = {} if bank is None else {"bank": bank}
    invoke(dock, "book", dict(run="shadow", ticket=ticket, limit_bps=5000, **combined))
    return invoke(dock, "stage", {"load": load, "ticket": ticket})
