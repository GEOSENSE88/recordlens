#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
명렬표 엑셀을 읽어 구조를 파악한다.
- 번호/이름 열 인식
- '입력' 열을 영역(세특/자율/동아리/진로/행발)으로 매핑 (헤더 부분일치)
- 세특 열 이름에 과목명이 있으면(예: 세특_한국지리) 과목명 추출
- 학생 수와 각 학생의 입력 메모를 출력

사용법:  python read_template.py <엑셀파일>
"""
import sys
import json
import pandas as pd

AREA_KEYWORDS = [
    ("세특", "세특"), ("세부능력", "세특"),
    ("자율", "자율"), ("자치", "자율"),
    ("동아리", "동아리"),
    ("진로", "진로"),
    ("행발", "행발"), ("종합의견", "행발"), ("행동특성", "행발"),
]


# 영역 입력이 아니라 참고 정보인 열 (예: 희망진로). '진로'라는 글자가 있어도
# 진로활동 입력으로 잡히지 않도록 먼저 걸러 낸다.
META_KEYWORDS = ("희망진로", "희망 진로", "희망분야", "희망 분야", "희망전공", "희망 전공", "진로희망")


def is_meta_col(header: str) -> bool:
    return any(k in str(header) for k in META_KEYWORDS)


def detect_area(header: str):
    """헤더 문자열에서 (영역키, 과목명 or None) 추출. 매칭 없으면 None."""
    h = str(header)
    if is_meta_col(h):
        return None
    for kw, area in AREA_KEYWORDS:
        if kw in h:
            subject = None
            if area == "세특":
                # 세특_한국지리 / 세특(한국지리) 형태에서 과목명 추출
                rest = h.replace("세부능력", "").replace("세특", "")
                rest = rest.strip(" _-()[]:：·")
                if rest and rest not in ("입력",):
                    subject = rest.replace("입력", "").strip(" _-()[]")
                    if not subject:
                        subject = None
            return area, subject
    return None


def find_name_col(cols):
    for c in cols:
        if any(k in str(c) for k in ("이름", "성명", "학생")):
            return c
    return None


def find_no_col(cols):
    for c in cols:
        if any(k in str(c) for k in ("번호", "번", "No", "no")):
            return c
    return None


def main():
    if len(sys.argv) < 2:
        print("사용법: python read_template.py <엑셀파일>")
        sys.exit(1)
    df = pd.read_excel(sys.argv[1], dtype=str).fillna("")
    cols = list(df.columns)
    name_col = find_name_col(cols)
    no_col = find_no_col(cols)

    meta_cols = [c for c in cols if is_meta_col(c)]
    area_cols = {}
    for c in cols:
        if c in (name_col, no_col):
            continue
        det = detect_area(c)
        if det:
            area, subject = det
            area_cols[c] = {"area": area, "subject": subject}

    print(f"파일: {sys.argv[1]}")
    print(f"학생 수: {len(df)}")
    print(f"이름 열: {name_col} / 번호 열: {no_col}")
    if meta_cols:
        print(f"참고 정보 열(희망진로 등, 문장에 직접 쓰지 않음): {meta_cols}")
    print("입력 열 -> 영역 매핑:")
    if not area_cols:
        print("  (인식된 입력 열 없음. 헤더에 세특/자율/동아리/진로/행발 키워드를 넣어 주세요.)")
    for c, meta in area_cols.items():
        subj = f"  과목명={meta['subject']}" if meta["subject"] else ""
        print(f"  '{c}' -> {meta['area']}{subj}")

    # 미리보기(최대 5명)
    print("\n미리보기:")
    for i, row in df.head(5).iterrows():
        nm = row.get(name_col, "") if name_col else ""
        memos = {c: row[c] for c in list(meta_cols) + list(area_cols) if row[c].strip()}
        print(f"  [{i}] {nm}: {json.dumps(memos, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
