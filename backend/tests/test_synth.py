"""The answer keys must match the data EXACTLY as the agent will see it (after CSV export + ingest)."""
import pytest

from insightagent.data.store import ingest_file, open_readonly
from insightagent.synth.__main__ import GENERATORS, write


@pytest.mark.parametrize("name", list(GENERATORS))
def test_answer_key_matches_ingested_csv(name, tmp_path):
    import json

    csv = write(tmp_path, 11, [name], with_seed_suffix=False)[0]
    key = json.loads(csv.with_name(f"{name}.answers.json").read_text())
    ds = ingest_file(csv, display_name=f"{key['table']}.csv")
    assert ds.table == key["table"]
    assert ds.row_count == key["rows"]
    con = open_readonly(ds)
    for ins in key["insights"]:
        for f in ins["facts"]:
            got = con.execute(f["sql"]).fetchone()[0]
            want = f["value"]
            if isinstance(want, (int, float)) and not isinstance(want, bool):
                assert float(got) == pytest.approx(want, rel=1e-6, abs=1e-3), (ins["id"], f["name"])
            else:
                assert str(got) == str(want), (ins["id"], f["name"])


def test_deterministic_and_seed_dependent():
    a, ka = GENERATORS["shopco"].generate(5)
    b, kb = GENERATORS["shopco"].generate(5)
    c, kc = GENERATORS["shopco"].generate(6)
    assert a.equals(b) and ka == kb
    assert ka["planted_params"] != kc["planted_params"]


@pytest.mark.parametrize("seed", range(1, 11))
def test_planted_signals_are_strong(seed):
    _, k = GENERATORS["shopco"].generate(seed)
    f = {x["name"]: x["value"] for i in k["insights"] for x in i["facts"]}
    assert f["total_change_pct_mar_vs_feb"] < -5  # there IS a drop to explain
    assert f["north_change_pct_mar_vs_feb"] < -25  # and North is clearly the driver
    assert f["duplicate_rows"] > 100
    assert f["error_rows"] >= 1
    assert f["electronics_return_rate_may_2026"] > 2 * f["electronics_return_rate_other_months"]
    assert f["missing_segment_partner_share"] == 100.0
