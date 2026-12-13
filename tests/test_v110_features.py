import io
import json
import os
import tempfile
from pathlib import Path

import docx
import openpyxl
import pytest

if "SWIMMATRIC_DB_PATH" not in os.environ:
    _tmp = Path(tempfile.mkdtemp(prefix="swimmatric_v110_test_"))
    os.environ["SWIMMATRIC_DATA_DIR"] = str(_tmp)
    os.environ["SWIMMATRIC_DB_PATH"] = str(_tmp / "v110_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.scoring import (  # noqa: E402
    compute_multi_watches_ms,
    compute_splits_from_raw,
    format_ms_to_rt,
    get_event_split_distances,
    parse_rt_to_ms,
)

client = TestClient(app)


def _make_workbook_bytes(unit_name: str, men_rows, relay_rows=None) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "报名表"
    ws.append(["测试游泳比赛报名表"])
    ws.append(["参赛单位", unit_name])
    ws.append(["比赛组别", "普通组"])
    ws.append(["学号", "男子姓名", "项目1", "项目2", "项目3", "项目4", "项目5", "类型"])
    for r in men_rows:
        ws.append(r)
    if relay_rows:
        ws.append([])
        ws.append(["性别", "接力项目", "报队数", "类型", "报名成绩"])
        for rr in relay_rows:
            ws.append(rr)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_file_list_append_and_single_file_remove():
    mid = client.post("/api/meets", json={"name": "预导入撤销测试赛", "preset": "university_standard"}).json()["id"]
    f1 = _make_workbook_bytes("甲学院", [["101", "张三", "50米自由泳", "", "", "", "", ""]])
    f2 = _make_workbook_bytes("乙学院", [["201", "李四", "50米自由泳", "", "", "", "", ""]])
    f3 = _make_workbook_bytes("错传学院", [["301", "王五", "50米自由泳", "", "", "", "", ""]])

    # Initial upload with 2 files (one is wrong)
    r1 = client.post(
        f"/api/meets/{mid}/import/preview-upload",
        files=[
            ("files", ("甲学院.xlsx", f1, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("错传学院.xlsx", f3, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    )
    assert r1.status_code == 200
    prev = r1.json()
    assert prev["stats"]["file_count"] == 2
    assert prev["stats"]["total_athletes"] == 2
    assert [f["file"] for f in prev["files"]] == ["甲学院.xlsx", "错传学院.xlsx"]

    # Append 3rd file onto existing preview
    r2 = client.post(
        f"/api/meets/{mid}/import/preview-upload",
        data={"existing_preview_json": json.dumps(prev, ensure_ascii=False)},
        files=[
            ("files", ("乙学院.xlsx", f2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    )
    assert r2.status_code == 200
    prev2 = r2.json()
    assert prev2["stats"]["file_count"] == 3
    assert prev2["stats"]["total_athletes"] == 3

    # Remove the wrongly uploaded file via /import/reaudit
    r3 = client.post(
        f"/api/meets/{mid}/import/reaudit",
        json={"preview_data": prev2, "remove_files": ["错传学院.xlsx"]},
    )
    assert r3.status_code == 200
    prev3 = r3.json()["preview"]
    assert prev3["stats"]["file_count"] == 2
    assert prev3["stats"]["total_athletes"] == 2
    assert {u["unit_name"] for u in prev3["units"]} == {"甲学院", "乙学院"}

    # Removing all remaining files returns None
    r4 = client.post(
        f"/api/meets/{mid}/import/reaudit",
        json={"preview_data": prev3, "remove_files": ["甲学院.xlsx", "乙学院.xlsx"]},
    )
    assert r4.status_code == 200
    assert r4.json()["preview"] is None


def test_unit_based_relay_manual_add_optional_lineup_and_program_hiding():
    mid = client.post(
        "/api/meets",
        json={"name": "接力逻辑测试赛", "preset": "university_standard", "venue": "华工游泳馆", "start_date": "2026-12-13"},
    ).json()["id"]

    # Import legacy sheet (2 swimmers mentioning relay -> no RELAY_SIZE_MISMATCH, members left unbound!)
    # plus a unit using the new dedicated relay section (2 teams)
    f_legacy = _make_workbook_bytes(
        "材料学院",
        [
            ["101", "材男1", "50米自由泳", "4×50米自由泳接力", "", "", "", ""],
            ["102", "材男2", "50米自由泳", "4×50米自由泳接力", "", "", "", ""],
            ["103", "材男3", "50米蝶泳", "", "", "", "", ""],
            ["104", "材男4", "50米蛙泳", "", "", "", "", ""],
        ],
    )
    f_new = _make_workbook_bytes(
        "计算机学院",
        [
            ["201", "计男1", "50米自由泳", "", "", "", "", ""],
            ["202", "计男2", "50米蝶泳", "", "", "", "", ""],
        ],
        relay_rows=[["男子", "4×50米自由泳接力", "2", "比赛", ""]],
    )

    prev = client.post(
        f"/api/meets/{mid}/import/preview-upload",
        files=[
            ("files", ("材料.xlsx", f_legacy, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
            ("files", ("计院.xlsx", f_new, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    ).json()
    assert all(w["code"] != "RELAY_SIZE_MISMATCH" for w in prev["warnings"])

    client.post(f"/api/meets/{mid}/import/commit", json={"preview_data": prev, "replace_existing": True})

    # Verify imported relays have empty relay_members (A1)
    events = client.get(f"/api/meets/{mid}/events").json()
    ev_relay = next(e for e in events if e["is_relay"] and e["gender"] == "男" and "自由泳" in e["name"])
    entries = client.get(f"/api/meets/{mid}/entries?event_id={ev_relay['id']}").json()
    assert len(entries) == 3  # 材料学院 (1) + 计算机学院 A队/B队 (2)
    assert all(ent["relay_members"] == [] for ent in entries)

    # Manually add a relay team for a newly created unit without specifying swimmers
    u_manual = client.post(f"/api/meets/{mid}/units", json={"name": "机械学院"}).json()["id"]
    a_m1 = client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u_manual, "name": "机男1", "gender": "男", "event_ids": []}).json()["id"]
    a_f1 = client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u_manual, "name": "机女1", "gender": "女", "event_ids": []}).json()["id"]

    r_add = client.post(
        f"/api/meets/{mid}/entries",
        json={"event_id": ev_relay["id"], "unit_id": u_manual, "is_relay_team": True, "relay_members": []},
    )
    assert r_add.status_code == 200
    manual_entry_id = r_add.json()["id"]
    assert r_add.json()["relay_team_label"] == "机械学院"

    # Lineup validation: wrong gender rejected, wrong unit rejected, duplicate rejected
    assert client.put(
        f"/api/meets/{mid}/entries/{manual_entry_id}",
        json={"relay_members": [{"athlete_id": a_f1, "leg": 1}]},
    ).status_code == 400
    all_aths = client.get(f"/api/meets/{mid}/athletes").json()
    mat_aths = [a for a in all_aths if a["unit_name"] == "材料学院"]
    assert client.put(
        f"/api/meets/{mid}/entries/{manual_entry_id}",
        json={"relay_members": [{"athlete_id": mat_aths[0]["id"], "leg": 1}]},
    ).status_code == 400
    assert client.put(
        f"/api/meets/{mid}/entries/{manual_entry_id}",
        json={"relay_members": [{"athlete_id": a_m1, "leg": 1}, {"athlete_id": a_m1, "leg": 2}]},
    ).status_code == 400

    # Valid lineup registered on 材料学院 relay team; 机械学院 stays empty
    mat_relay = next(e for e in entries if e["unit_name"] == "材料学院")
    r_lineup = client.put(
        f"/api/meets/{mid}/entries/{mat_relay['id']}",
        json={
            "relay_members": [
                {"athlete_id": mat_aths[0]["id"], "leg": 1},
                {"athlete_id": mat_aths[1]["id"], "leg": 2},
                {"athlete_id": mat_aths[2]["id"], "leg": 3},
                {"athlete_id": mat_aths[3]["id"], "leg": 4},
            ]
        },
    )
    assert r_lineup.status_code == 200

    # Seed & record relay results
    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 42})
    sheet = client.get(f"/api/meets/{mid}/results/event/{ev_relay['id']}").json()
    lanes = [ln for h in sheet["heats"] for ln in h["lanes"]]
    mat_lane = next(ln for ln in lanes if ln["entry_id"] == mat_relay["id"])
    mech_lane = next(ln for ln in lanes if ln["entry_id"] == manual_entry_id)
    client.put(
        f"/api/meets/{mid}/results/event/{ev_relay['id']}",
        json={
            "results": [
                {"lane_id": mat_lane["lane_id"], "result_time_str": "1:48.50", "status": "OK"},
                {"lane_id": mech_lane["lane_id"], "result_time_str": "1:51.20", "status": "OK"},
            ]
        },
    )

    # 1) 秩序册 (program.docx) must NOT show specific relay swimmers in heat tables!
    prog_doc = docx.Document(io.BytesIO(client.get(f"/api/meets/{mid}/export/program.docx").content))
    # Last table in program.docx belongs to relay heats -> must not list '材男1 材男2'
    last_tbl_text = " ".join(cell.text for row in prog_doc.tables[-1].rows for cell in row.cells)
    assert "材料学院" in last_tbl_text
    assert "材男1" not in last_tbl_text

    # 2) Results (bulletin.docx) MUST show registered relay swimmers for 材料学院 and blank for 机械学院!
    bul_doc = docx.Document(io.BytesIO(client.get(f"/api/meets/{mid}/export/bulletin.docx?event_id={ev_relay['id']}").content))
    res_tbl = bul_doc.tables[1]  # table 0 is 2-row header, table 1 is results
    row_texts = [[c.text.strip() for c in r.cells] for r in res_tbl.rows]
    mat_row = next(r for r in row_texts if "材料学院" in r[2])
    mech_row = next(r for r in row_texts if "机械学院" in r[2])
    assert "材男1" in mat_row[3] and "材男4" in mat_row[3]
    assert mech_row[3] == ""

    # 3) Registration template includes dedicated relay block and round-trips cleanly on upload!
    tpl_wb = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/meets/{mid}/export/registration-template.xlsx").content))
    ws_tpl = tpl_wb["报名表"]
    all_tpl_text = "\n".join(str(c.value or "") for row in ws_tpl.iter_rows() for c in row)
    assert "接力项目报名" in all_tpl_text
    ws_tpl["C3"] = "电信学院"
    ws_tpl["A10"] = "301"
    ws_tpl["B10"] = "电男1"
    ws_tpl["C10"] = "50米自由泳"
    # Fill 报队数=1 on the first relay row in the template
    for r_idx in range(34, ws_tpl.max_row + 1):
        if str(ws_tpl.cell(r_idx, 2).value or "").endswith("接力"):
            ws_tpl.cell(r_idx, 3, 1)
            break
    tpl_buf = io.BytesIO()
    tpl_wb.save(tpl_buf)
    rt_prev = client.post(
        f"/api/meets/{mid}/import/preview-upload",
        files=[("files", ("电信学院报名表.xlsx", tpl_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
    ).json()
    assert rt_prev["stats"]["total_athletes"] == 1
    assert len(rt_prev["relay_registrations"]) == 1
    assert rt_prev["relay_registrations"][0]["unit_name"] == "电信学院"
    assert rt_prev["relay_registrations"][0]["team_count"] == 1


def test_rt_splits_behind_and_reference_results_book_format():
    # Unit tests for RT & split intervals
    assert parse_rt_to_ms("0.68") == 680
    assert parse_rt_to_ms("68") == 680
    assert parse_rt_to_ms(".70") == 700
    assert parse_rt_to_ms("-0.03") == -30
    assert format_ms_to_rt(680) == "0.68"
    assert format_ms_to_rt(-30) == "-0.03"
    assert get_event_split_distances(50, 50) == []
    assert get_event_split_distances(50, 100) == [50, 100]
    assert get_event_split_distances(50, 200) == [50, 100, 150, 200]
    assert get_event_split_distances(25, 50) == [25, 50]
    assert get_event_split_distances(25, 100) == [25, 50, 75, 100]
    assert get_event_split_distances(50, 400, long_step=100) == [100, 200, 300, 400]

    sps = compute_splits_from_raw([
        {"distance": 50, "cum_str": "28.15"},
        {"distance": 100, "cum_str": "1:02.33"},
    ])
    assert sps[0]["lap_str"] == "28.15"
    assert sps[1]["lap_str"] == "34.18"

    with pytest.raises(ValueError):
        compute_splits_from_raw([
            {"distance": 50, "cum_str": "35.00"},
            {"distance": 100, "cum_str": "30.00"},
        ])

    # Full API + Word/Excel export check with R.T. & Splits toggled OFF vs ON
    mid = client.post(
        "/api/meets",
        json={
            "name": "参考格式测试锦标赛",
            "preset": "university_standard",
            "venue": "滁州奥体中心游泳馆",
            "start_date": "2026-11-11",
        },
    ).json()["id"]
    u1 = client.post(f"/api/meets/{mid}/units", json={"name": "华南理工"}).json()["id"]
    u2 = client.post(f"/api/meets/{mid}/units", json={"name": "华南师大"}).json()["id"]
    events = client.get(f"/api/meets/{mid}/events").json()
    ev100 = next(e for e in events if e["gender"] == "男" and e["distance"] == 100 and not e["is_relay"])

    client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u1, "name": "王子拓", "gender": "男", "event_ids": [ev100["id"]]})
    client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u2, "name": "颜宸", "gender": "男", "event_ids": [ev100["id"]]})
    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 1})

    sheet = client.get(f"/api/meets/{mid}/results/event/{ev100['id']}").json()
    lns = [ln for h in sheet["heats"] for ln in h["lanes"]]
    l_w = next(ln for ln in lns if ln["name"] == "王子拓")
    l_y = next(ln for ln in lns if ln["name"] == "颜宸")

    # Save with R.T. + Splits (leave result_time_str omitted to confirm auto-sync from 100M split!)
    r_save = client.put(
        f"/api/meets/{mid}/results/event/{ev100['id']}",
        json={
            "results": [
                {
                    "lane_id": l_w["lane_id"],
                    "reaction_time_str": "68",
                    "splits": [
                        {"distance": 50, "cum_str": "28.15"},
                        {"distance": 100, "cum_str": "1:02.33"},
                    ],
                    "status": "OK",
                },
                {
                    "lane_id": l_y["lane_id"],
                    "reaction_time_str": "0.70",
                    "splits": [
                        {"distance": 50, "cum_str": "26.47"},
                        {"distance": 100, "cum_str": "1:03.47"},
                    ],
                    "status": "OK",
                },
            ]
        },
    )
    assert r_save.status_code == 200
    ranked = r_save.json()["ranked"]
    assert ranked[0]["name"] == "王子拓"
    assert ranked[0]["result_time_str"] == "1:02.33"
    assert ranked[0]["reaction_time_str"] == "0.68"
    assert ranked[0]["behind_str"] == ""
    assert ranked[0]["splits"][1]["lap_str"] == "34.18"
    assert ranked[1]["name"] == "颜宸"
    assert ranked[1]["behind_str"] == "1.14"

    # Case A: enable_rt=False, enable_splits=False, show_behind=False -> columns hidden, NO 组名次!
    client.put(f"/api/meets/{mid}", json={"config": {"enable_rt": False, "enable_splits": False, "show_behind": False}})
    rb_off = docx.Document(io.BytesIO(client.get(f"/api/meets/{mid}/export/results-book.docx").content))
    # Table 0 = standings, 1 = medals, 2 = event header, 3 = event results
    hdr_off = [c.text.strip() for c in rb_off.tables[3].rows[0].cells]
    assert "组名次" not in hdr_off and "组排名" not in hdr_off
    assert "R.T." not in hdr_off and "50M" not in hdr_off and "落后" not in hdr_off
    # Header left should say '第1场，第9项' WITHOUT date or start time!
    ev_hdr_cells = [c.text.strip() for row in rb_off.tables[2].rows for c in row.cells]
    assert f"第1场，第{ev100['event_no']}项" == ev_hdr_cells[0]
    assert "08:30" not in ev_hdr_cells[0]
    assert "2026-11-11" in ev_hdr_cells[2]
    assert "滁州奥体中心游泳馆" in ev_hdr_cells[5]

    # Case B: enable_rt=True, enable_splits=True, show_behind=True -> columns shown in both DOCX and XLSX!
    client.put(f"/api/meets/{mid}", json={"config": {"enable_rt": True, "enable_splits": True, "show_behind": True}})
    rb_on = docx.Document(io.BytesIO(client.get(f"/api/meets/{mid}/export/results-book.docx").content))
    hdr_on = [c.text.strip() for c in rb_on.tables[3].rows[0].cells]
    assert hdr_on[:9] == ["名次", "组/道", "单位", "运动员", "R.T.", "50M", "100M", "成绩", "落后"]
    row1_on = [c.text.strip() for c in rb_on.tables[3].rows[1].cells]
    assert row1_on[4] == "0.68"
    assert "1:02.33" in row1_on[6] and "(34.18)" in row1_on[6]

    wb_on = openpyxl.load_workbook(io.BytesIO(client.get(f"/api/meets/{mid}/export/results-book.xlsx").content))
    ws3 = wb_on["项目成绩表"]
    ws3_headers = [ws3.cell(4, c).value for c in range(1, 12)]
    assert "组名次" not in ws3_headers
    assert ws3_headers[:9] == ["名次", "组/道", "单位", "运动员", "R.T.", "50M", "100M", "成绩", "落后"]


def test_multi_watch_scut_preset_and_anti_cache_headers():
    # 1. Multi-watch median math (4 watches & 5 watches)
    assert compute_multi_watches_ms([25100, 25300, 25400, 25900]) == 25350
    assert compute_multi_watches_ms([25100, 25310, 25320, 25900]) == 25320  # 0.005s rounds up to slower 0.01s
    assert compute_multi_watches_ms([25000, 25200, 25450, 25700, 25900]) == 25450

    # 2. SCUT 金阳光杯 preset populates all recurring official meet metadata & 19 events
    r_scut = client.post("/api/meets", json={"name": "", "preset": "scut_jinyangguang"})
    assert r_scut.status_code == 200
    m = r_scut.json()
    mid = m["id"]
    assert "华南理工大学“金阳光杯”游泳挑战赛" in m["name"]
    assert m["organizer"] == "华南理工大学体育运动委员会"
    assert m["undertaker"] == "体育学院"
    assert m["co_organizer"] == "华南理工大学游泳协会"
    assert m["venue"] == "华南理工大学五山校区道明游泳馆"
    assert m["pool_length"] == 50 and m["lane_count"] == 8
    assert m["config"]["strip_school_prefix"] == "华南理工大学"
    assert m["stats"]["events"] == 19
    assert "道明游泳馆" in m["regulations_text"]

    # 3. API 5-watch round-trip on a lane
    uid = client.post(f"/api/meets/{mid}/units", json={"name": "材料学院"}).json()["id"]
    ev1 = client.get(f"/api/meets/{mid}/events").json()[0]
    client.post(f"/api/meets/{mid}/athletes", json={"unit_id": uid, "name": "张测试", "gender": "男", "event_ids": [ev1["id"]]})
    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 1})
    ln_id = client.get(f"/api/meets/{mid}/results/event/{ev1['id']}").json()["heats"][0]["lanes"][0]["lane_id"]
    r_save = client.put(
        f"/api/meets/{mid}/results/event/{ev1['id']}",
        json={
            "results": [
                {
                    "lane_id": ln_id,
                    "watches_str": ["25.10", "25.30", "25.45", "25.70", "25.90"],
                    "status": "OK",
                }
            ]
        },
    )
    assert r_save.status_code == 200
    saved_lane = r_save.json()["heats"][0]["lanes"][0]
    assert saved_lane["result_time_str"] == "25.45"
    assert saved_lane["watches_str"] == ["25.10", "25.30", "25.45", "25.70", "25.90"]

    # 4. Anti-cache headers on HTML and /api/health + build_id exposure
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert "no-store" in r_health.headers.get("cache-control", "")
    assert r_health.json().get("build_id")
    assert isinstance(r_health.json().get("pid"), int)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "no-store" in r_root.headers.get("cache-control", "")

