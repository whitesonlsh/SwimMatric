import os
import tempfile
from pathlib import Path

import openpyxl

# Isolate test DB before importing backend
_tmp_dir = Path(tempfile.mkdtemp(prefix="swimmatric_test_"))
os.environ["SWIMMATRIC_DATA_DIR"] = str(_tmp_dir)
os.environ["SWIMMATRIC_DB_PATH"] = str(_tmp_dir / "test.db")

from fastapi.testclient import TestClient  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.scoring import compute_hand_watches_ms, format_ms_to_time, parse_time_to_ms  # noqa: E402
from backend.services.seeding import center_out_lane_order  # noqa: E402

client = TestClient(app)


def _create_synthetic_registration_folder(base_dir: Path) -> Path:
    """
    Create realistic multi-unit Suomei-format Excel workbooks in a temp folder:
      - 6 units (5 regular faculties + 1 sports faculty with both regular & exhibition sheets)
      - Duplicate rows across sheets to verify deduplication
      - Dirty event aliases (e.g. '50蝶', '4*50米自由泳') to verify normalization
      - 8 exhibition relay swimmers to verify >4-member A/B team auto-splitting
      - Sparse event columns & prefix stripping ('XX大学')
    """
    reg_dir = base_dir / "synthetic_entries"
    reg_dir.mkdir(parents=True, exist_ok=True)

    def _write_unit_wb(filename: str, sheets_spec):
        wb = openpyxl.Workbook()
        first = True
        for sheet_name, unit_title, group_label, men_rows, women_rows in sheets_spec:
            ws = wb.active if first else wb.create_sheet(sheet_name)
            ws.title = sheet_name
            first = False
            ws.append(["XX大学游泳比赛电子报名表"])
            ws.append(["参赛单位", unit_title])
            ws.append(["比赛组别", group_label])
            ws.append(["领队", "领队甲"])
            ws.append(["教练", "教练乙"])
            ws.append(["学号", "男子姓名", "单项1", "单项2", "接力1", "接力2", "单项5", "类型"])
            for r in men_rows:
                ws.append(r)
            ws.append(["学号", "女子姓名", "单项1", "单项2", "接力1", "接力2", "单项5", "类型"])
            for r in women_rows:
                ws.append(r)
        wb.save(reg_dir / filename)

    faculties = [
        ("计算机科学与工程学院", "CS"),
        ("材料科学与工程学院", "MS"),
        ("机械与汽车工程学院", "ME"),
        ("自动化科学与工程学院", "AU"),
        ("土木与交通学院", "CE"),
    ]

    for idx, (fname_unit, code) in enumerate(faculties, start=1):
        men_rows = [
            [f"2026{idx}01", f"{code}男1", "50米自由泳", "50蝶泳", "4*50米自由泳", "", "", ""],
            [f"2026{idx}02", f"{code}男2", "50米蝶泳", "100米自由泳", "4×50米自由泳接力", "", "", ""],
            [f"2026{idx}03", f"{code}男3", "50米自由泳", "100米蛙泳", "4×50米自由泳接力", "", "", ""],
            [f"2026{idx}04", f"{code}男4", "100米仰泳" if idx <= 4 else "50米蛙泳", "100米蝶泳" if idx <= 3 else "", "4×50米自由泳接力", "", "", ""],
        ]
        women_rows = [
            [f"2026{idx}51", f"{code}女1", "50米自由泳", "50米蛙泳", "4×50米自由泳接力", "", "", ""],
            [f"2026{idx}52", f"{code}女2", "50米自由泳", "100米仰泳" if idx <= 2 else "50米仰泳", "", "", "", ""],
        ]
        # Add an intentional duplicate row on sheet 2 for faculty #1 to verify deduplication
        sheets = [("报名表", f"XX大学{fname_unit}", "普通组", men_rows, women_rows)]
        if idx == 1:
            sheets.append(("重复副本", f"XX大学{fname_unit}", "普通组", [men_rows[0]], []))
        _write_unit_wb(f"{fname_unit}报名表.xlsx", sheets)

    # Sports faculty: sheet 1 regular, sheet 2 exhibition (8 men with relay -> auto-splits into A/B teams!)
    pe_regular_men = [
        ["2026901", "体院普通男1", "50米蝶泳", "50米自由泳", "", "", "", ""],
        ["2026902", "体院普通男2", "50米蝶泳", "100米仰泳", "", "", "", ""],
    ]
    pe_exh_men = [
        [f"202680{i}", f"测试男{i}", "50米蝶泳" if i <= 2 else "50米自由泳", "100米仰泳" if i == 1 else "", "4×50米自由泳接力", "", "", "测试"]
        for i in range(1, 9)
    ]
    _write_unit_wb(
        "体育学院报名表.xlsx",
        [
            ("普通组", "体育学院", "普通组", pe_regular_men, []),
            ("测试组", "", "专业测试组", pe_exh_men, []),
        ],
    )
    return reg_dir


def test_time_parser_and_watches():
    assert parse_time_to_ms("25.37") == 25370
    assert parse_time_to_ms("0:25.37") == 25370
    assert parse_time_to_ms("2537") == 25370
    assert parse_time_to_ms("10757") == 67570
    assert parse_time_to_ms("1:07.57") == 67570
    assert parse_time_to_ms("1:07:57") == 67570
    assert parse_time_to_ms("1：07。5") == 67500
    assert format_ms_to_time(25370) == "25.37"
    assert format_ms_to_time(67570) == "1:07.57"
    assert compute_hand_watches_ms(25300, 25500, 25410) == 25410
    assert compute_hand_watches_ms(25300, 25400, None) == 25350
    assert center_out_lane_order(8) == [4, 5, 3, 6, 2, 7, 1, 8]
    assert center_out_lane_order(6) == [3, 4, 2, 5, 1, 6]


def test_full_meet_lifecycle_synthetic():
    # 1. Create standard 19-event university meet preset
    r = client.post("/api/meets", json={
        "name": "2026年示例高校游泳锦标赛",
        "preset": "university_standard",
        "config": {"strip_school_prefix": "XX大学"},
    })
    assert r.status_code == 200
    meet = r.json()
    mid = meet["id"]
    assert meet["lane_count"] == 8
    assert meet["stats"]["events"] == 19

    # 2. Preview & audit synthetic multi-unit Excel folder
    reg_folder = _create_synthetic_registration_folder(_tmp_dir)
    r = client.post(f"/api/meets/{mid}/import/preview-folder", json={"folder_path": str(reg_folder)})
    assert r.status_code == 200
    preview = r.json()
    assert preview["stats"]["unit_count"] == 6
    assert preview["stats"]["official_athletes"] == 32  # 5*6 + 2
    assert preview["stats"]["exhibition_athletes"] == 8
    assert preview["stats"]["total_athletes"] == 40
    assert preview["stats"]["duplicates_removed_count"] == 1

    # Confirm audit detects under-minimum-entry events (e.g. women 100m backstroke has 2 entries < 3)
    codes = [w["code"] for w in preview["warnings"]]
    assert "UNDER_MIN_ENTRIES" in codes

    # 3. Commit import with >4-member relay auto-splitting enabled
    r = client.post(f"/api/meets/{mid}/import/commit", json={
        "preview_data": preview,
        "replace_existing": True,
        "auto_split_relay_teams": True,
    })
    assert r.status_code == 200
    committed = r.json()
    assert committed["athletes_created"] == 40
    assert committed["units_total"] == 6

    # 4. Auto-assign bib numbers
    r = client.post(f"/api/meets/{mid}/units/auto-bibs")
    assert r.status_code == 200
    assert r.json()["assigned"] == 40

    # 5. Multi-event conflicts check
    r = client.get(f"/api/meets/{mid}/conflicts")
    assert r.status_code == 200
    assert r.json()["multi_event_athlete_count"] > 0

    # 6. Auto-seed all events and verify exhibition contiguous high edge lane rule
    r = client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 42})
    assert r.status_code == 200

    heats_data = client.get(f"/api/meets/{mid}/heats").json()
    for ev in heats_data["events"]:
        if ev["exhibition_count"] > 0 and ev["heats"]:
            for h in ev["heats"][:-1]:
                assert all(not ln["is_exhibition"] for ln in h["lanes"]), f"Exhibition in non-last heat: {ev['full_name']}"
            last_h = ev["heats"][-1]
            exh_lanes = sorted(ln["lane_no"] for ln in last_h["lanes"] if ln["is_exhibition"])
            expected_lanes = list(range(8 - len(exh_lanes) + 1, 9))
            assert exh_lanes == expected_lanes, f"{ev['full_name']}: expected {expected_lanes}, got {exh_lanes}"

    # Verify Event #16 (男子4×50米自由泳接力) split 8 exhibition swimmers into 2 teams on lanes 7 & 8
    ev16 = next(e for e in heats_data["events"] if e["event_no"] == 16)
    assert ev16["exhibition_count"] == 2
    ev16_exh_lanes = sorted(ln["lane_no"] for ln in ev16["heats"][-1]["lanes"] if ln["is_exhibition"])
    assert ev16_exh_lanes == [7, 8]

    # 7. Enter results on Event #3 (男子50米蝶泳: 12 official + 2 exhibition)
    ev3 = next(e for e in heats_data["events"] if e["event_no"] == 3)
    res_sheet = client.get(f"/api/meets/{mid}/results/event/{ev3['id']}").json()
    all_lanes = [ln for h in res_sheet["heats"] for ln in h["lanes"]]
    off_lanes = [ln for ln in all_lanes if not ln["is_exhibition"]]
    exh_lanes = [ln for ln in all_lanes if ln["is_exhibition"]]
    assert len(off_lanes) == 12
    assert len(exh_lanes) == 2

    payload_results = [
        # Fastest times for exhibition swimmers — must NOT take official rank or points
        {"lane_id": exh_lanes[0]["lane_id"], "result_time_str": "2400", "status": "OK"},
        {"lane_id": exh_lanes[1]["lane_id"], "result_time_str": "2410", "status": "OK"},
        # 1st place (9 pts)
        {"lane_id": off_lanes[0]["lane_id"], "result_time_str": "2600", "status": "OK"},
        # Tied 2nd place -> (7 + 6) / 2 = 6.5 pts each, skips 3rd
        {"lane_id": off_lanes[1]["lane_id"], "result_time_str": "27.50", "status": "OK"},
        {"lane_id": off_lanes[2]["lane_id"], "watch1_str": "27.40", "watch2_str": "27.50", "watch3_str": "27.60", "status": "OK"},
        # 4th place (5 pts)
        {"lane_id": off_lanes[3]["lane_id"], "result_time_str": "28.00", "status": "OK"},
        # Simplified statuses: DNS, DSQ with reason, OTHER with custom note
        {"lane_id": off_lanes[4]["lane_id"], "status": "DNS"},
        {"lane_id": off_lanes[5]["lane_id"], "status": "DSQ", "remark": "抢跳"},
        {"lane_id": off_lanes[6]["lane_id"], "status": "OTHER", "remark": "中途抽筋退赛"},
    ]

    r = client.put(f"/api/meets/{mid}/results/event/{ev3['id']}", json={"results": payload_results})
    assert r.status_code == 200
    ranked_by_id = {x["lane_id"]: x for x in r.json()["ranked"]}

    for ln in exh_lanes:
        it = ranked_by_id[ln["lane_id"]]
        assert it["overall_rank"] is None
        assert it["points"] == 0.0
        assert it["remark"] == "测试"
        assert it["result_time_str"].startswith("24.")

    assert ranked_by_id[off_lanes[0]["lane_id"]]["overall_rank"] == 1
    assert ranked_by_id[off_lanes[0]["lane_id"]]["points"] == 9.0
    assert ranked_by_id[off_lanes[1]["lane_id"]]["overall_rank"] == 2
    assert ranked_by_id[off_lanes[1]["lane_id"]]["points"] == 6.5
    assert ranked_by_id[off_lanes[2]["lane_id"]]["overall_rank"] == 2
    assert ranked_by_id[off_lanes[2]["lane_id"]]["points"] == 6.5
    assert ranked_by_id[off_lanes[3]["lane_id"]]["overall_rank"] == 4
    assert ranked_by_id[off_lanes[3]["lane_id"]]["points"] == 5.0
    assert ranked_by_id[off_lanes[4]["lane_id"]]["remark"] == "DNS"
    assert ranked_by_id[off_lanes[5]["lane_id"]]["remark"] == "DSQ(抢跳)"
    assert ranked_by_id[off_lanes[6]["lane_id"]]["remark"] == "中途抽筋退赛"

    # Relay double points on Event #16
    r16_sheet = client.get(f"/api/meets/{mid}/results/event/{ev16['id']}").json()
    r16_off = [ln for h in r16_sheet["heats"] for ln in h["lanes"] if not ln["is_exhibition"]]
    r16_save = client.put(f"/api/meets/{mid}/results/event/{ev16['id']}", json={
        "results": [{"lane_id": r16_off[0]["lane_id"], "result_time_str": "15230", "status": "OK"}]
    })
    assert r16_save.status_code == 200
    r16_first = next(x for x in r16_save.json()["ranked"] if x["lane_id"] == r16_off[0]["lane_id"])
    assert r16_first["overall_rank"] == 1
    assert r16_first["result_time_str"] == "1:52.30"
    assert r16_first["points"] == 18.0

    # 8. Standings: 0-point teams have rank = None
    st = client.get(f"/api/meets/{mid}/standings").json()
    assert len(st["team_standings"]) == 6
    zero_teams = [u for u in st["team_standings"] if u["total_points"] == 0]
    assert all(u["rank"] is None for u in zero_teams)

    # 9. Verify EVERY export endpoint (including single-event timing sheet) returns valid OOXML/ZIP
    export_paths = [
        f"/api/meets/{mid}/export/program.docx",
        f"/api/meets/{mid}/export/program.xlsx",
        f"/api/meets/{mid}/export/call-sheet.docx",
        f"/api/meets/{mid}/export/timing-sheet.docx",
        f"/api/meets/{mid}/export/timing-sheet.docx?event_id={ev3['id']}",
        f"/api/meets/{mid}/export/bulletin.docx?event_id={ev3['id']}",
        f"/api/meets/{mid}/export/results-book.docx",
        f"/api/meets/{mid}/export/results-book.xlsx",
        f"/api/meets/{mid}/export/certificates.docx?mode=full",
        f"/api/meets/{mid}/export/certificates.docx?mode=overlay",
        f"/api/meets/{mid}/export/awards.xlsx",
        f"/api/meets/{mid}/export/registration-template.xlsx",
        "/api/backup/download",
    ]
    for path in export_paths:
        resp = client.get(path)
        assert resp.status_code == 200, f"Export failed: {path}"
        assert len(resp.content) > 1000, f"Export unexpectedly empty: {path}"
        assert resp.content[:2] == b"PK", f"Invalid zip/ooxml header for {path}"

    # 10. Combined events & independent per-event ranking
    ev11 = next(e for e in heats_data["events"] if e["event_no"] == 11)  # 男100米蝶泳 (3人)
    ev14 = next(e for e in heats_data["events"] if e["event_no"] == 14)  # 男100米仰泳 (5+1人)
    r_comb = client.post(f"/api/meets/{mid}/heats/combine", json={
        "primary_event_id": ev11["id"],
        "secondary_event_ids": [ev14["id"]],
    })
    assert r_comb.status_code == 200
    assert r_comb.json()["heats"] >= 1

    comb_sheet = client.get(f"/api/meets/{mid}/results/event/{ev11['id']}").json()
    comb_lanes = [ln for h in comb_sheet["heats"] for ln in h["lanes"]]
    ev11_lane = next(ln for ln in comb_lanes if ln["event_id"] == ev11["id"] and not ln["is_exhibition"])
    ev14_lane = next(ln for ln in comb_lanes if ln["event_id"] == ev14["id"] and not ln["is_exhibition"])
    assert client.put(f"/api/meets/{mid}/results/event/{ev11['id']}", json={
        "results": [
            {"lane_id": ev11_lane["lane_id"], "result_time_str": "10800", "status": "OK"},
            {"lane_id": ev14_lane["lane_id"], "result_time_str": "10900", "status": "OK"},
        ]
    }).status_code == 200

    ev11_res = client.get(f"/api/meets/{mid}/results/event/{ev11['id']}").json()
    ev14_res = client.get(f"/api/meets/{mid}/results/event/{ev14['id']}").json()
    assert next(x for x in ev11_res["ranked"] if x["lane_id"] == ev11_lane["lane_id"])["overall_rank"] == 1
    assert next(x for x in ev14_res["ranked"] if x["lane_id"] == ev14_lane["lane_id"])["overall_rank"] == 1

    assert client.post(f"/api/meets/{mid}/heats/uncombine/{ev11['id']}").status_code == 200

    # 11. Print-data JSON bundle
    pd = client.get(f"/api/meets/{mid}/print-data")
    assert pd.status_code == 200
    assert len(pd.json()["event_results"]) == 19
