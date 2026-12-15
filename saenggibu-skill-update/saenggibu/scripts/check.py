#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
생기부 특기사항 문장 검사기.

한 문장(특기사항 초안)을 받아 규정 위반을 잡아 준다:
  1) 글자수/바이트 한도 (NEIS: 한글 3Byte, 영문·숫자 1Byte, 엔터 1Byte)
  2) 특수문자·문단구분 기호 사용 (기재요령상 지양)
  3) 기재 금지 표현 (어학시험, 수상/대회, 대학·기관명 패턴 등)
  4) 명사형 종결 여부 (개조식 문체)
그리고 규정 위반과 별도로, 학종(학생부종합전형) 관점의 참고 신호를 'advice'로 알려 준다.
  - 수동 서술어(조사함, 알게 됨 등)만 있고 주도적 서술어가 없음
  - 사고 과정 신호(비교, 분석, 원인, 근거, 수정, 확장 등)가 없음
  - 감상·다짐형 마무리, 빈 칭찬, 교육 이수형 자율활동
  advice는 규정 위반이 아니므로 'ok' 판정에 영향을 주지 않는다.
  기준: references/hakjong-strategy.md

사용법 (CLI):
    python check.py --area 세특 --text "지역 문제를 ... 확장함."
    echo "문장" | python check.py --area 진로
영역(--area): 세특 | 자율 | 동아리 | 진로 | 행발  (개인세특/인적 등도 500 처리)

import 해서 쓰기:
    from check import check_text
    result = check_text("문장", "세특")   # dict 반환
"""
import argparse
import re
import sys
import unicodedata

# 영역별 최대 글자수(한글 기준). 바이트 한도 = 글자수 * 3
AREA_LIMITS = {
    "세특": 500, "과목세특": 500, "개인세특": 500,
    "자율": 500, "자치": 500, "동아리": 500, "진로": 500,
    "행발": 300, "종합의견": 300, "행동특성": 300,
    "인적": 500, "출결": 500,
}

# 지양해야 할 특수문자 / 문단구분 기호
FORBIDDEN_CHARS = {
    "·": "가운데점(·)", "ㆍ": "가운데점(ㆍ)", "・": "가운데점(・)",
    "•": "불릿(•)", "∙": "불릿(∙)", "°": "도(°)",
    "‘": "왼따옴표(‘)", "’": "오른따옴표(’)",
    "“": "왼겹따옴표(“)", "”": "오른겹따옴표(”)",
    "‹": "홑화살괄호(‹)", "›": "홑화살괄호(›)",
    "「": "낫표(「)", "」": "낫표(」)",
    "『": "겹낫표(『)", "』": "겹낫표(』)",
    "…": "말줄임표(…)", "→": "화살표(→)", "⇒": "화살표(⇒)",
    "※": "참고표(※)", "★": "별(★)", "☆": "별(☆)",
    "●": "원(●)", "○": "원(○)", "◎": "이중원(◎)",
    "▶": "삼각형(▶)", "▲": "삼각형(▲)",
    "∼": "물결(∼)", "～": "물결(～)",
}
# 원문자·괄호숫자 (문단구분 기호)
CIRCLED = set("①②③④⑤⑥⑦⑧⑨⑩㉠㉡㉢㉣ⓐⓑⓒ")

# 기재 금지 표현 패턴
BANNED_PATTERNS = [
    (r"TOEIC|TOEFL|TEPS|토익|토플|텝스|HSK|JLPT|DELE|아이엘츠|IELTS|오픽|OPIC", "어학인증시험"),
    (r"모의고사|전국연합|학력평가|수능\s*\d|등급|백분위|표준점수", "모의고사·성적 관련"),
    (r"(수상|입상|장려상|최우수상|우수상|금상|은상|동상|대상)\b", "수상 실적"),
    (r"경시대회|공모전|올림피아드|경진대회", "교외 대회"),
    (r"[가-힣]{1,6}(대학교|대학|대)\s*(에|의|\b)|[A-Za-z]{2,}\s*University", "대학명 추정"),
    (r"학원|과외|인강|강사", "사교육 기관·강사"),
    (r"주민등록번호|연락처|휴대폰|010[-\s]?\d{3,4}", "개인정보"),
    (r"아버지|어머니|부모(님)?|가정형편|사업|회사를?\s*운영", "부모·가정 배경 추정"),
]

# ---- 학종 참고 신호 (references/hakjong-strategy.md 2-4, 3항) ----
# 단순 조사·수용형 서술어 (건국대 가이드: 수동적 기술)
PASSIVE_VERBS = r"(조사함|조사하였음|알게\s?됨|알게\s?되었음|정리함|정리하였음|참여함|참여하였음|발표함|발표하였음|시청함|들음|청취함|이해함|배움)"
# 주도적·탐색적 서술어
ACTIVE_VERBS = r"(분석|비교|검증|검토|설계|수정|제안|제시|해석|추론|탐색|확장|해결|규명|도출|고안|재구성|측정|실험|적용|구조화|반박|논증|시각화)"
# 사고 과정 신호 (질문, 가설, 근거, 한계, 수정, 확장)
PROCESS_SIGNALS = r"(의문|질문|궁금|예상|가설|원인|근거|변수|조건|차이|비교|분석|한계|오차|수정|보완|다시|재실험|후속|확장|대안|관점)"
# 감상·다짐형 표현
REFLECTION_ONLY = r"(깨달음|깨닫게|느낌|느꼈|느끼게|다짐|중요성을\s?(이해|알게|인식))"
# 근거 없이 쓰이기 쉬운 빈 칭찬
EMPTY_PRAISE = r"(열심히|성실히\s?참여|적극적으로\s?참여함|최선을\s?다함)"
# 교육 이수형 자율활동
TRAINING_ONLY = r"(교육을\s?받|영상을\s?시청|강연을\s?(들|청취)|특강을\s?(들|청취)|교육에\s?참여함)"

PROCESS_AREAS = {"세특", "과목세특", "개인세특", "자율", "자치", "동아리", "진로"}


def hakjong_advice(text: str, area: str) -> list:
    """학종 관점 참고 신호. 규정 위반이 아니라 기록의 질을 높일 여지를 알려 준다."""
    advice = []
    if area in PROCESS_AREAS:
        has_active = re.search(ACTIVE_VERBS, text) is not None
        passive = re.findall(PASSIVE_VERBS, text)
        if passive and not has_active:
            advice.append("[학종 참고] 수동 서술어(" + ", ".join(sorted(set(passive))[:4])
                          + ")만 있음. 메모에 근거가 있으면 분석함, 비교함, 수정함, 확장함 등으로 과정을 드러낼 것.")
        if len(re.findall(PROCESS_SIGNALS, text)) < 2:
            advice.append("[학종 참고] 사고 과정 신호(질문, 비교, 원인, 근거, 수정, 확장)가 거의 없음. "
                          "메모에 재료가 없으면 지어내지 말고 교사에게 보완 질문을 남길 것.")
        m = re.search(REFLECTION_ONLY, text)
        if m:
            advice.append(f"[학종 참고] 감상형 표현 '{m.group(0)}'. 생각이 어떻게 달라졌는지, "
                          "다음에 무엇이 궁금해졌는지로 바꿀 수 있는지 확인.")
    if area in ("자율", "자치"):
        m = re.search(TRAINING_ONLY, text)
        if m:
            advice.append(f"[학종 참고] 교육 이수형 서술 '{m.group(0)}'. 교육 후 문제 인식, 실천, "
                          "변화가 메모에 있으면 이어서 쓸 것.")
    m = re.search(EMPTY_PRAISE, text)
    if m:
        advice.append(f"[학종 참고] 근거 없는 칭찬이 되기 쉬운 표현 '{m.group(0)}'. 구체적 행동으로 바꿀 것.")
    return advice


# 명사형 종결로 인정할 어미(문장 마지막)
NOMINAL_ENDINGS = ("함", "임", "됨", "음", "옴", "짐", "봄", "함.", "임.", "됨.", "음.")


def count_bytes(text: str) -> int:
    """NEIS 방식 바이트: 한글 등 다바이트 문자 3, ASCII 1, 엔터 1."""
    total = 0
    for ch in text:
        if ch == "\n":
            total += 1
        elif ord(ch) < 128:
            total += 1
        else:
            total += 3
    return total


def check_text(text: str, area: str) -> dict:
    area_key = area.strip()
    limit_chars = AREA_LIMITS.get(area_key, 500)
    limit_bytes = limit_chars * 3

    text = text.rstrip("\n")
    n_chars = len(text.replace("\n", ""))
    n_bytes = count_bytes(text)

    issues = []

    # 1) 길이
    if n_bytes > limit_bytes:
        issues.append(f"[초과] {n_bytes}Byte로 한도 {limit_bytes}Byte({limit_chars}자) 초과. "
                      f"약 {(n_bytes - limit_bytes + 2)//3}자 분량 줄여야 함.")
    elif n_bytes > limit_bytes * 0.95:
        issues.append(f"[주의] {n_bytes}/{limit_bytes}Byte로 한도의 95% 이상. 여유 적음.")

    # 2) 특수문자
    found_special = []
    for ch in set(text):
        if ch in FORBIDDEN_CHARS:
            found_special.append(FORBIDDEN_CHARS[ch])
        elif ch in CIRCLED:
            found_special.append(f"원문자({ch})")
    if found_special:
        issues.append("[특수문자] 지양 대상 발견: " + ", ".join(sorted(set(found_special)))
                      + " -> 쉼표(,)나 일반 표기로 대체.")

    # 3) 금지 표현
    for pattern, label in BANNED_PATTERNS:
        m = re.search(pattern, text)
        if m:
            issues.append(f"[금지표현] {label}: '{m.group(0)}' 감지 -> 삭제·확인 필요.")

    # 4) 명사형 종결(각 문장 끝)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]
    bad_end = []
    for s in sentences:
        core = s.rstrip(".!? ")
        if not core:
            continue
        if not core.endswith(tuple(e.rstrip(".") for e in NOMINAL_ENDINGS)):
            # 서술형 종결 흔적
            if re.search(r"(했다|한다|하였다|이다|된다|같다|보인다|웠다)$", core):
                bad_end.append(s[:20])
    if bad_end:
        issues.append("[문체] 서술형 종결 추정(명사형 '~함'으로): " + " / ".join(bad_end))

    return {
        "area": area_key,
        "chars": n_chars,
        "bytes": n_bytes,
        "limit_chars": limit_chars,
        "limit_bytes": limit_bytes,
        "ok": len(issues) == 0,
        "issues": issues,
        "advice": hakjong_advice(text, area_key),
    }


def _format(result: dict) -> str:
    head = (f"[{result['area']}] {result['chars']}자 / {result['bytes']}Byte "
            f"(한도 {result['limit_chars']}자 = {result['limit_bytes']}Byte)")
    lines = [head + ("  =>  규정 통과" if result["ok"] else "")]
    lines += ["  - " + i for i in result["issues"]]
    lines += ["  * " + a for a in result.get("advice", [])]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="생기부 특기사항 검사기")
    ap.add_argument("--area", required=True, help="세특|자율|동아리|진로|행발 등")
    ap.add_argument("--text", help="검사할 문장(생략 시 표준입력)")
    args = ap.parse_args()
    text = args.text if args.text is not None else sys.stdin.read()
    print(_format(check_text(text, args.area)))


if __name__ == "__main__":
    main()
