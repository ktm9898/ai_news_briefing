import html as html_lib
import logging
import re
import requests

logger = logging.getLogger(__name__)


def _strip_tags(raw_html: str) -> str:
    """HTML 태그 제거 및 공백 정리"""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def get_weather_info() -> str:
    """
    네이버 검색('서울날씨')에서 기상청 발표 서울 지역 당일 날씨 정보를 상세히 추출합니다.
    (현재 기온, 체감온도, 어제 대비 기온 차, 최저/최고 기온, 오전/오후 하늘 상태 및 강수확률, 미세먼지/초미세먼지)

    외부 API 폴백 없이 네이버 날씨 파싱에 집중하며, 핵심 항목 파싱 실패 시 명확한 경고 로그를 남깁니다.
    """
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }
        url = "https://search.naver.com/search.naver?query=서울날씨"
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        page_html = response.text

        missing_fields = []

        # 1. 현재 기온 (영하/소수점 포함)
        cur_temp_match = re.search(
            r'<div class="temperature_text">.*?<span class="blind">현재 온도</span>\s*(-?\d+(?:\.\d+)?)',
            page_html,
            re.S,
        )
        cur_temp = cur_temp_match.group(1) if cur_temp_match else None
        if cur_temp is None:
            missing_fields.append("현재기온")

        # 2. 현재 날씨 상태
        weather_desc_match = re.search(
            r'<span class="weather before_slash">([^<]+)</span>',
            page_html,
        )
        weather_desc = weather_desc_match.group(1).strip() if weather_desc_match else None
        if weather_desc is None:
            missing_fields.append("현재날씨")

        # 3. 어제 대비 기온 차 (예: "어제보다 1° 높아요", "어제와 같아요")
        compare_text = None
        summary_p_match = re.search(
            r'<div class="temperature_info">.*?<p class="summary">(.*?)</p>',
            page_html,
            re.S,
        )
        if summary_p_match:
            summary_inner = summary_p_match.group(1)
            # weather before_slash 부분을 제외하고 비교 문구만 정리
            summary_without_weather = re.sub(
                r'<span class="weather before_slash">.*?</span>',
                "",
                summary_inner,
                flags=re.S,
            )
            cleaned_compare = _strip_tags(summary_without_weather)
            if cleaned_compare:
                compare_text = cleaned_compare

        # 4. 체감온도
        feels_like_match = re.search(
            r'<dt class="term">체감</dt>\s*<dd class="desc">([^<]+)</dd>',
            page_html,
        )
        feels_like = feels_like_match.group(1).strip() if feels_like_match else None

        # 5. 주간 예보 카드의 '오늘' 항목에서 최저/최고 기온 및 오전/오후 예보·강수확률 추출
        temp_min = None
        temp_max = None
        am_info = None
        pm_info = None

        today_block_match = re.search(
            r'<li class="week_item[^"]*">.*?<strong class="day">오늘</strong>.*?</li>',
            page_html,
            re.S,
        )
        if today_block_match:
            today_html = today_block_match.group(0)

            lowest_match = re.search(
                r'<span class="lowest"><span class="blind">최저기온</span>\s*(-?\d+(?:\.\d+)?)°?</span>',
                today_html,
            )
            highest_match = re.search(
                r'<span class="highest"><span class="blind">최고기온</span>\s*(-?\d+(?:\.\d+)?)°?</span>',
                today_html,
            )
            temp_min = lowest_match.group(1) if lowest_match else None
            temp_max = highest_match.group(1) if highest_match else None

            # 오전/오후 강수확률 및 날씨 상태
            period_matches = re.findall(
                r'<strong class="time">(오전|오후)</strong>\s*'
                r'<span class="rainfall">([^<]+)</span>.*?'
                r'<i class="wt_icon[^"]*"><span class="blind">([^<]+)</span></i>',
                today_html,
                re.S,
            )
            for period, rain_prob, sky in period_matches:
                entry = f"{sky.strip()}(강수확률 {rain_prob.strip()})"
                if period == "오전":
                    am_info = entry
                elif period == "오후":
                    pm_info = entry
        else:
            missing_fields.append("오늘예보블록")

        if temp_min is None:
            missing_fields.append("최저기온")
        if temp_max is None:
            missing_fields.append("최고기온")

        # 6. 미세먼지 / 초미세먼지
        fine_dust_match = re.search(
            r'<strong class="title">미세먼지</strong>\s*<span class="txt">([^<]+)</span>',
            page_html,
        )
        ultra_dust_match = re.search(
            r'<strong class="title">초미세먼지</strong>\s*<span class="txt">([^<]+)</span>',
            page_html,
        )
        fine_dust = fine_dust_match.group(1).strip() if fine_dust_match else None
        ultra_dust = ultra_dust_match.group(1).strip() if ultra_dust_match else None

        if missing_fields:
            logger.warning(
                f"[네이버 날씨 파싱 주의] 일부 항목 추출 실패: {', '.join(missing_fields)} "
                "(네이버 검색 HTML 구조 변경 여부 확인 필요)"
            )

        # 구조화된 상세 날씨 요약 조합 (AI가 자연스러운 오프닝 멘트로 가공하도록 원본 수치 제공)
        parts = []

        current_bits = []
        if cur_temp is not None:
            current_bits.append(f"현재 {cur_temp}도")
        if weather_desc:
            current_bits.append(weather_desc)
        if feels_like:
            current_bits.append(f"체감 {feels_like.replace('°', '도')}")
        if compare_text:
            current_bits.append(compare_text.replace("°", "도"))
        if current_bits:
            parts.append("현재: " + ", ".join(current_bits))

        if temp_min is not None and temp_max is not None:
            parts.append(f"오늘 기온: 최저 {temp_min}도 / 최고 {temp_max}도")
        elif temp_min is not None:
            parts.append(f"오늘 최저기온: {temp_min}도")
        elif temp_max is not None:
            parts.append(f"오늘 최고기온: {temp_max}도")

        period_bits = []
        if am_info:
            period_bits.append(f"오전 {am_info}")
        if pm_info:
            period_bits.append(f"오후 {pm_info}")
        if period_bits:
            parts.append("하늘/강수: " + ", ".join(period_bits))

        dust_bits = []
        if fine_dust:
            dust_bits.append(f"미세먼지 {fine_dust}")
        if ultra_dust:
            dust_bits.append(f"초미세먼지 {ultra_dust}")
        if dust_bits:
            parts.append("대기질: " + ", ".join(dust_bits))

        if not parts:
            logger.error("[네이버 날씨 파싱 실패] 추출된 날씨 항목이 전혀 없습니다.")
            return "서울 날씨 정보 파싱 실패"

        result = "서울 오늘 날씨 — " + " | ".join(parts)
        logger.info(f"네이버 날씨 수집 완료: {result}")
        return result

    except Exception as e:
        logger.error(f"네이버 날씨 정보 가져오기 실패: {e}")
        return "서울 날씨 정보 수집 실패"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(get_weather_info())
