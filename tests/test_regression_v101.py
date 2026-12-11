import io
import os
import tempfile
from pathlib import Path

import docx
import openpyxl
import pytest
from PIL import Image

# Ensure isolated temporary database when running pytest standalone on this file
if "SWIMMATRIC_DB_PATH" not in os.environ:
    _tmp = Path(tempfile.mkdtemp(prefix="swimmatric_reg_test_"))
    os.environ["SWIMMATRIC_DATA_DIR"] = str(_tmp)
    os.environ["SWIMMATRIC_DB_PATH"] = str(_tmp / "reg_test.db")

from fastapi.testclient import TestClient  # noqa: E402
from backend.database import SessionLocal  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.importer import normalize_event_name  # noqa: E402
from backend.services.scoring import compute_hand_watches_ms, parse_time_to_ms  # noqa: E402
from sqlalchemy import text  # noqa: E402

client = TestClient(app)


def test_v101_time_parser_and_hand_watches():
    # Reject seconds >= 60 even when minutes == 0 (e.g. typo '253.7', '0:85.37', or shorthand '6025')
    for invalid in ("85.37", "253.7", "0:85.37", "1:60.00", "6025"):
        with pytest.raises(ValueError):
            parse_time_to_ms(invalid)

    # 2-watch 0.005s FINA slower-0.01s rounding (both odd and even centiseconds round up)
    assert compute_hand_watches_ms(25310, 25320, None) == 25320
    assert compute_hand_watches_ms(25320, 25330, None) == 25330


def test_v101_importer_aliases_split_rows_seq_col_and_fullwidth_spaces():
    assert normalize_event_name("50蝶") == "50米蝶泳"
    assert normalize_event_name("50自") == "50米自由泳"
    assert normalize_event_name("100蛙") == "100米蛙泳"
    assert normalize_event_name("100仰") == "100米仰泳"
    assert normalize_event_name("200混") == "200米混合泳"
    assert normalize_event_name("50米自") == "50米自由泳"
    assert normalize_event_name("4*50自接") == "4×50米自由泳接力"
    assert normalize_event_name("4*50混接") == "4×50米混合泳接力"

    mid = client.post("/api/meets", json={"name": "v1.0.1导入回归测试", "preset": "university_standard"}).json()["id"]

    # Workbook with full-width spaces, leading 序号 column,小学乙组 (not exhibition), and split sheets for same athlete
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "单项"
    ws1.append(["参赛\u3000单位：", "第一实验学院"])
    ws1.append(["领\u3000队：", "陈老师"])
    ws1.append(["比赛组别：", "小学乙组"])
    ws1.append(["序号", "学号", "男子姓名", "单项1"])
    ws1.append([1, "202601", "张飞鱼", "50自"])
    ws2 = wb.create_sheet("接力")
    ws2.append(["参赛单位", "第一实验学院"])
    ws2.append(["比赛组别", "小学乙组"])
    ws2.append(["序号", "学号", "男子姓名", "接力1"])
    ws2.append([1, "202601", "张飞鱼", "4*50自接"])
    buf = io.BytesIO()
    wb.save(buf)

    prev = client.post(
        f"/api/meets/{mid}/import/preview-upload",
        files=[("files", ("test.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
    ).json()
    assert prev["units"][0]["unit_name"] == "第一实验学院"
    assert prev["units"][0]["leader"] == "陈老师"
    assert len(prev["athletes"]) == 1
    ath = prev["athletes"][0]
    assert ath["is_exhibition"] is False
    assert ath["events"] == ["50米自由泳", "4×50米自由泳接力"]


def test_v101_combined_lock_reseed_and_status_sync():
    mid = client.post("/api/meets", json={"name": "并组与锁定回归赛", "preset": "university_standard"}).json()["id"]
    u1 = client.post(f"/api/meets/{mid}/units", json={"name": "甲院"}).json()["id"]
    u2 = client.post(f"/api/meets/{mid}/units", json={"name": "乙院"}).json()["id"]
    evs = client.get(f"/api/meets/{mid}/events").json()
    ev1, ev2, ev3 = evs[0], evs[2], evs[4]

    for i in range(3):
        client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u1, "name": f"甲{i}", "gender": "男", "event_ids": [ev1["id"], ev3["id"]]})
        client.post(f"/api/meets/{mid}/athletes", json={"unit_id": u2, "name": f"乙{i}", "gender": "男", "event_ids": [ev2["id"]]})

    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 7})
    client.post(f"/api/meets/{mid}/heats/combine", json={"primary_event_id": ev1["id"], "secondary_event_ids": [ev2["id"]]})

    # Re-seeding primary event detaches and re-seeds secondary event cleanly (0 orphaned swimmers)
    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"event_ids": [ev1["id"]]})
    ev2_sheet = client.get(f"/api/meets/{mid}/results/event/{ev2['id']}").json()
    assert sum(len(h["lanes"]) for h in ev2_sheet["heats"]) == 3

    # Re-combine and lock primary: secondary is also locked and protected from full auto-seed, swap, and add-heat
    client.post(f"/api/meets/{mid}/heats/combine", json={"primary_event_id": ev1["id"], "secondary_event_ids": [ev2["id"]]})
    client.put(f"/api/meets/{mid}/events/{ev1['id']}", json={"heats_locked": True})
    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 9})

    heats_map = {e["id"]: e for e in client.get(f"/api/meets/{mid}/heats").json()["events"]}
    assert heats_map[ev1["id"]]["heats"][0]["is_combined"] is True
    assert len(heats_map[ev1["id"]]["heats"][0]["lanes"]) == 6
    assert len(heats_map[ev2["id"]]["heats"]) == 0

    # Locked heat rejects add-heat and swap-lane
    assert client.post(f"/api/meets/{mid}/heats/{ev1['id']}/add-heat").status_code == 400
    lane_id = heats_map[ev1["id"]]["heats"][0]["lanes"][0]["lane_id"]
    assert client.post(f"/api/meets/{mid}/heats/swap-lane", json={
        "source_lane_id": lane_id,
        "target_heat_id": heats_map[ev1["id"]]["heats"][0]["id"],
        "target_lane_no": 1,
    }).status_code == 400
    # Cross-event swap rejected even when unlocked
    client.put(f"/api/meets/{mid}/events/{ev1['id']}", json={"heats_locked": False})
    assert client.post(f"/api/meets/{mid}/heats/swap-lane", json={
        "source_lane_id": lane_id,
        "target_heat_id": heats_map[ev3["id"]]["heats"][0]["id"],
        "target_lane_no": 1,
    }).status_code == 400


def test_v101_scoring_decrement_cancel_delete_and_exports():
    mid = client.post("/api/meets", json={
        "name": "计分与导出回归赛",
        "preset": "university_standard",
        "config": {"admission_count": 8, "decrement_admission": True},
    }).json()["id"]
    units = [client.post(f"/api/meets/{mid}/units", json={"name": f"队{i}"}).json()["id"] for i in range(1, 11)]
    evs = client.get(f"/api/meets/{mid}/events").json()
    ev_3p, ev_9p = evs[0]["id"], evs[1]["id"]

    for i in range(3):
        client.post(f"/api/meets/{mid}/athletes", json={"unit_id": units[i], "name": f"男{i+1}", "gender": "男", "event_ids": [ev_3p]})
    for i in range(9):
        client.post(f"/api/meets/{mid}/athletes", json={"unit_id": units[i], "name": f"女{i+1}", "gender": "女", "event_ids": [ev_9p]})

    client.post(f"/api/meets/{mid}/heats/auto-seed", json={"random_seed": 11})

    # 3 swimmers with decrement_admission=True -> only top 2 admitted (3rd gets 0 pts, no bronze medal, no certificate)
    l3 = [ln for h in client.get(f"/api/meets/{mid}/results/event/{ev_3p}").json()["heats"] for ln in h["lanes"]]
    res3 = client.put(f"/api/meets/{mid}/results/event/{ev_3p}", json={
        "results": [
            {"lane_id": l3[0]["lane_id"], "result_time_str": "25.00", "status": "OK"},
            {"lane_id": l3[1]["lane_id"], "result_time_str": "26.00", "status": "OK"},
            {"lane_id": l3[2]["lane_id"], "result_time_str": "27.00", "status": "OK"},
        ]
    }).json()
    third = next(x for x in res3["ranked"] if x["overall_rank"] == 3)
    assert third["points"] == 0.0
    assert third["admitted"] is False
    awards = client.get(f"/api/meets/{mid}/awards").json()
    assert all(a["name"] != third["name"] for a in awards["individual_awards"])

    # Deleting 1st place athlete automatically promotes 2nd place to 1st place
    first = next(x for x in res3["ranked"] if x["overall_rank"] == 1)
    client.delete(f"/api/meets/{mid}/athletes/{first['athlete_id']}")
    after_del = client.get(f"/api/meets/{mid}/results/event/{ev_3p}").json()["ranked"]
    assert after_del[0]["overall_rank"] == 1 and after_del[0]["points"] == 9.0

    # WEBP cover upload + program.docx export + overlay certificate positioned frames + backup restore while DB active
    img_buf = io.BytesIO()
    Image.new("RGB", (24, 24), (20, 100, 180)).save(img_buf, format="WEBP")
    assert client.post(
        f"/api/meets/{mid}/cover",
        data={"kind": "logo"},
        files={"file": ("logo.webp", img_buf.getvalue(), "image/webp")},
    ).status_code == 200
    assert client.get(f"/api/meets/{mid}/export/program.docx").status_code == 200

    client.put(f"/api/meets/{mid}", json={
        "config": {"certificate_layout": {"fields": {"recipient": {"x": 88, "y": 66, "size": 29, "bold": True}}}}
    })
    overlay_doc = docx.Document(io.BytesIO(client.get(f"/api/meets/{mid}/export/certificates.docx?mode=overlay").content))
    assert "w:framePr" in overlay_doc._element.xml
    assert any(round(r.font.size.pt, 1) == 29.0 for p in overlay_doc.paragraphs for r in p.runs if r.font.size)

    bkp = client.get("/api/backup/download").content
    s_open = SessionLocal()
    try:
        s_open.execute(text("SELECT count(*) FROM meets")).fetchall()
        assert client.post("/api/backup/restore", files={"file": ("b.zip", bkp, "application/zip")}).status_code == 200
    finally:
        s_open.close()
