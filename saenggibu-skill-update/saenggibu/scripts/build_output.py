#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
작성 결과(JSON)를 원본 명렬표에 붙여 결과 엑셀을 만든다.
각 영역마다 [결과 문장] + [바이트] + [검토] 열을 추가하고, check.py로 검사한 결과를
검토 열에 표시한다. 검토 열이 '확인'이면 규정 위반 가능성이 있으니 사람이 봐야 한다.

결과 JSON 형식(리스트):
[
  {"row": 0, "이름": "홍길동",
   "outputs": {
       "세특": {"text": "문장...", "subject": "한국지리"},
       "진로": {"text": "문장..."}
   }},
  ...
]
- row: 원본 df의 0부터 시작하는 행 인덱스(권장). 없으면 '이름'으로 매칭.
- outputs의 키는 영역(세특/자율/동아리/진로/행발). subject는 세특에서만 선택.
- questions(선택): 메모가 빈약할 때 교사에게 묻는 근거 보완 질문 리스트.
  예: {"text": "...", "questions": ["예상과 다른 점이 있었나요?"]}
  (references/hakjong-strategy.md 11항)
- 검토 열: 규정 위반이 있으면 '확인: ...', 없으면 'OK'. 그 뒤에 학종 참고 신호와
  근거 보완 질문을 덧붙인다. 학종 참고는 규정 위반이 아니므로 '확인' 판정과는 별개다.

사용법:  python build_output.py <입력엑셀> <결과JSON> <출력엑셀>
"""
import sys
import json
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from check import check_text  # noqa: E402

AREA_ORDER = ["세특", "자율", "동아리", "진로", "행발"]
AREA_LABEL = {"세특": "세특", "자율": "자율활동", "동아리": "동아리활동",
              "진로": "진로활동", "행발": "행동특성및종합의견"}


def main():
    if len(sys.argv) < 4:
        print("사용법: python build_output.py <입력엑셀> <결과JSON> <출력엑셀>")
        sys.exit(1)
    in_xlsx, results_json, out_xlsx = sys.argv[1], sys.argv[2], sys.argv[3]

    df = pd.read_excel(in_xlsx, dtype=str).fillna("")
    with open(results_json, encoding="utf-8") as f:
        results = json.load(f)

    name_col = next((c for c in df.columns
                     if any(k in str(c) for k in ("이름", "성명", "학생"))), None)

    # 등장한 영역 수집(열 순서 결정)
    used_areas = []
    for r in results:
        for area in r.get("outputs", {}):
            if area not in used_areas:
                used_areas.append(area)
    used_areas.sort(key=lambda a: AREA_ORDER.index(a) if a in AREA_ORDER else 99)

    # 결과 열 초기화
    new_cols = {}
    for area in used_areas:
        lab = AREA_LABEL.get(area, area)
        for suffix in ("_결과", "_바이트", "_검토"):
            col = f"{lab}{suffix}"
            new_cols[col] = [""] * len(df)

    review_flags = []  # (row, area, issues)
    advice_count = 0
    for r in results:
        idx = r.get("row")
        if idx is None and name_col:
            match = df.index[df[name_col].astype(str).str.strip() == str(r.get("이름", "")).strip()]
            idx = int(match[0]) if len(match) else None
        if idx is None or idx >= len(df):
            continue
        for area, payload in r.get("outputs", {}).items():
            text = payload.get("text", "") if isinstance(payload, dict) else str(payload)
            if not text.strip():
                continue
            res = check_text(text, area)
            lab = AREA_LABEL.get(area, area)
            new_cols[f"{lab}_결과"][idx] = text
            new_cols[f"{lab}_바이트"][idx] = f"{res['chars']}자/{res['bytes']}B(한도{res['limit_bytes']}B)"
            review = "OK" if res["ok"] else "확인: " + " | ".join(res["issues"])
            extras = list(res.get("advice", []))
            questions = payload.get("questions", []) if isinstance(payload, dict) else []
            if questions:
                extras.append("[근거 보완 질문] " + " / ".join(questions))
            if extras:
                review += "\n" + "\n".join(extras)
            new_cols[f"{lab}_검토"][idx] = review
            if not res["ok"]:
                review_flags.append((idx, area, res["issues"]))
            if extras:
                advice_count += 1

    for col, vals in new_cols.items():
        df[col] = vals

    # 엑셀 저장 + 서식
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="생기부")
        ws = writer.sheets["생기부"]
        header_fill = PatternFill("solid", fgColor="2F5597")
        warn_fill = PatternFill("solid", fgColor="FCE4D6")    # 규정 위반 확인 필요
        advice_fill = PatternFill("solid", fgColor="FFF2CC")  # 학종 참고, 근거 보완 질문
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        # 열 너비 및 줄바꿈
        for col_cells in ws.columns:
            header = str(col_cells[0].value or "")
            width = 55 if header.endswith("_결과") or header.endswith("_검토") else 12
            ws.column_dimensions[col_cells[0].column_letter].width = width
            for c in col_cells[1:]:
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if header.endswith("_검토") and str(c.value).startswith("확인"):
                    c.fill = warn_fill
                elif header.endswith("_검토") and "\n" in str(c.value or ""):
                    c.fill = advice_fill

    print(f"저장 완료: {out_xlsx}")
    print(f"학생 {len(df)}명 / 작성 영역 {used_areas}")
    if review_flags:
        print(f"검토 필요 {len(review_flags)}건:")
        for idx, area, issues in review_flags[:20]:
            print(f"  행{idx} [{area}] {issues[0]}")
    else:
        print("규정 검사: 전부 통과.")
    if advice_count:
        print(f"학종 참고·보완 질문이 달린 기록 {advice_count}건 (검토 열 참고, 규정 위반 아님).")


if __name__ == "__main__":
    main()
