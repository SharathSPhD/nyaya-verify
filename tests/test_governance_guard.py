import importlib.util
import os
import tempfile
from pathlib import Path

PAT = Path(tempfile.mkdtemp()) / "pat.txt"
PAT.write_text("header:^Restricted,Header\nrow:(^|,)restricted-src(,|$)\n")
os.environ["GOVERNANCE_RESTRICTED"] = str(PAT)

spec = importlib.util.spec_from_file_location("gc", Path(__file__).resolve().parent.parent / "scripts/governance_check.py")
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)

HEADER = "txn_id,ts,src_account,dst_account,amount,currency,payment_format,source\n"


def _scan(tmp_path, name, text):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return gc.scan([p], tmp_path)


def test_row_pattern_is_caught(tmp_path):
    assert _scan(tmp_path, "ledger/t.csv", HEADER + "T1,2022-01-01,A-1,A-2,10,GBP,ach,restricted-src\n")


def test_source_json_with_nc_licence_is_caught(tmp_path):
    assert _scan(tmp_path, "x/SOURCE.json", '{"licence": "non-commercial"}')


def test_header_pattern_is_caught(tmp_path):
    assert _scan(tmp_path, "a.csv", "Restricted,Header,x\n1,2,3\n")


def test_clean_synthetic_ledger_passes(tmp_path):
    assert not _scan(tmp_path, "ok.csv", HEADER + "T1,2022-01-01,ACC-1,ACC-2,10,GBP,ach,generated\n")
