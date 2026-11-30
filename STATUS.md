# Status | 마지막: 2026-11-30
## 현재 작업
AdSense '가치 없는 콘텐츠(저가치)' 반려 대응 — 전 글 시각 자료 + 중복 템플릿 정리 완료(코드·콘텐츠 측). 재신청 전 사용자 작업 대기.
## 최근 변경 (최근 5개만)
- 11-30: 블로그 240편 전부에 주제별 SVG 인포그래픽 1장씩 삽입(`assets/figures/*.svg`, `<figure class="post-figure">`), `scripts/build_article_figures.py`로 재생성
- 11-30: 중복·기계적 섹션 정리 — 답변 2중 표기 통합(141편), `Answer in plain English`·`Editorial boundary`·`What not to overclaim`·`Decision boundary and next step` 제거(541개 섹션), 스캐폴드 제목 교체(330개), 목차 재생성(240편) — `scripts/upgrade_article_structure.py`
- 11-30: sitemap.xml 블로그 240 URL lastmod 갱신
- 11-09: 필명 편집자(Alex Morgan, 가제) About·글 JSON-LD author Person 적용
- 11-09: About 페이지 히어로 이미지 + alt 추가
## TODO
- [ ] AdSense 대시보드 Privacy & messaging에서 EEA/UK 동의 메시지 켜기 (사용자)
- [ ] 크롤링 대기 후 AdSense 재신청, ads.txt 인식 확인 (사용자)
- [ ] 실명 편집자 정보 확정 시 `Alex Morgan` 일괄 치환 + About 문구 수정
## 결정사항
- 편집자는 필명(가제): 허위 자격 표기는 정책 위험이라 경력 미기재
- 배포: git push → 자동 배포(라이브 응답 `x-release-commit` 헤더로 커밋 확인)
- 이미지: 스톡 사진 대신 사이트 자체 데이터(계산기 기본값·근거 사다리·신호등)만 도식화. 새 수치 창작 금지
- 남은 한계: 본문 문장 자체의 기계적 표현(예: "the issue around X depends on a guess")은 미수정. 문장 단위 재작성은 글별 개별 검수가 필요해 이번 범위에서 제외
## 주의
- 글별 고유 본문(주제 섹션·Practical next step)은 건드리지 않음. 삭제한 것은 100~240편에 그대로 반복되던 보일러플레이트만
- lint/build 직접 실행 금지, `python3 scripts/audit_heading_uniqueness.py`·`python3 scripts/content_quality.py --content-dir blog`로 검증
