from datetime import datetime, timedelta
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="LifeWeather | 생활환경 최적화 분석",
    page_icon="🌤️",
    layout="centered",
)

if "mode" not in st.session_state:
    st.session_state.mode = None

REGION_INFO = {
    "부산": {
        "nx": 98,
        "ny": 76,
        "temp": [10, 10, 11, 13, 15, 17, 18, 17, 15, 13, 12, 11],
        "rh": [68, 65, 58, 50, 45, 43, 45, 50, 56, 62, 66, 69],
        "ws": [2.2, 2.4, 2.8, 3.1, 3.3, 3.0, 2.7, 2.3, 2.0, 1.8, 1.6, 1.5],
        "pm10": [34, 32, 30, 28, 26, 25, 27, 30, 35, 38, 36, 35],
        "pm25": [18, 17, 15, 14, 13, 12, 14, 16, 19, 21, 20, 19],
    },
    "서울": {
        "nx": 60,
        "ny": 127,
        "temp": [7, 7, 9, 12, 14, 16, 16, 14, 12, 10, 8, 7],
        "rh": [72, 68, 58, 48, 42, 40, 43, 49, 57, 64, 69, 73],
        "ws": [1.4, 1.6, 2.0, 2.4, 2.6, 2.5, 2.2, 1.8, 1.5, 1.3, 1.2, 1.1],
        "pm10": [42, 40, 38, 35, 32, 30, 33, 39, 46, 50, 47, 44],
        "pm25": [24, 22, 20, 18, 16, 15, 17, 21, 26, 29, 27, 25],
    },
    "대구": {
        "nx": 89,
        "ny": 90,
        "temp": [8, 9, 11, 14, 17, 18, 18, 16, 14, 11, 9, 8],
        "rh": [66, 60, 52, 43, 38, 37, 40, 46, 54, 60, 65, 68],
        "ws": [1.6, 1.9, 2.3, 2.7, 2.9, 2.8, 2.5, 2.1, 1.7, 1.4, 1.3, 1.2],
        "pm10": [36, 35, 33, 30, 28, 27, 29, 32, 37, 40, 38, 36],
        "pm25": [19, 18, 16, 15, 14, 13, 15, 17, 20, 22, 21, 20],
    },
    "인천": {
        "nx": 55,
        "ny": 124,
        "temp": [8, 8, 10, 12, 14, 15, 15, 14, 12, 10, 9, 8],
        "rh": [74, 70, 62, 53, 47, 45, 48, 54, 61, 67, 71, 74],
        "ws": [2.5, 2.8, 3.2, 3.5, 3.7, 3.5, 3.1, 2.7, 2.4, 2.1, 1.9, 1.8],
        "pm10": [45, 43, 40, 36, 33, 31, 34, 40, 47, 52, 49, 46],
        "pm25": [25, 23, 21, 19, 17, 16, 18, 22, 27, 30, 28, 26],
    },
}


def get_kma_base_datetime(now: datetime) -> tuple[str, str]:
    base_hours = [2, 5, 8, 11, 14, 17, 20, 23]
    adjusted = now - timedelta(minutes=10)
    valid_hours = [h for h in base_hours if h <= adjusted.hour]
    if valid_hours:
        base_h = valid_hours[-1]
        base_date = adjusted.strftime("%Y%m%d")
    else:
        base_h = 23
        base_date = (adjusted - timedelta(days=1)).strftime("%Y%m%d")
    return base_date, f"{base_h:02d}00"


@st.cache_data(ttl=1800, show_spinner="기상청 예보를 불러오는 중...")
def fetch_kma_weather(region: str, service_key: str) -> pd.DataFrame | None:
    info = REGION_INFO[region]
    now = datetime.now()
    base_date, base_time = get_kma_base_datetime(now)

    url = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
    params = {
        "serviceKey": service_key,
        "pageNo": 1,
        "numOfRows": 250,
        "dataType": "JSON",
        "base_date": base_date,
        "base_time": base_time,
        "nx": info["nx"],
        "ny": info["ny"],
    }
    res = requests.get(url, params=params, timeout=10)
    res.raise_for_status()
    data = res.json()

    items = (
        data.get("response", {})
        .get("body", {})
        .get("items", {})
        .get("item", [])
    )
    if not isinstance(items, list) or not items:
        return None

    bucket: dict[str, dict[str, float]] = {}
    for it in items:
        fdate = str(it.get("fcstDate", ""))
        ftime = str(it.get("fcstTime", ""))
        if len(fdate) < 8 or len(ftime) < 2:
            continue
        dt_key = f"{fdate[4:6]}/{fdate[6:8]} {ftime[:2]}:00"
        bucket.setdefault(dt_key, {})
        cat = it.get("category")
        try:
            fval = float(it.get("fcstValue"))
        except (TypeError, ValueError):
            continue
        if cat == "TMP":
            bucket[dt_key]["기온"] = fval
        elif cat == "REH":
            bucket[dt_key]["상대습도"] = fval
        elif cat == "WSD":
            bucket[dt_key]["풍속"] = fval

    rows = []
    for dt_key, vals in sorted(bucket.items()):
        if {"기온", "상대습도", "풍속"}.issubset(vals.keys()):
            idx = len(rows) % len(info["pm10"])
            rows.append({
                "시간": dt_key,
                "기온": vals["기온"],
                "상대습도": vals["상대습도"],
                "풍속": vals["풍속"],
                "PM10": info["pm10"][idx],
                "PM2.5": info["pm25"][idx],
            })
    if not rows:
        return None
    return pd.DataFrame(rows).head(12)


def build_sample_weather(region: str, start_hour: int) -> pd.DataFrame:
    info = REGION_INFO[region]
    hours = [(start_hour + i) % 24 for i in range(12)]
    return pd.DataFrame({
        "시간": [f"{h:02d}:00" for h in hours],
        "기온": [info["temp"][i] for i in range(12)],
        "상대습도": [info["rh"][i] for i in range(12)],
        "풍속": [info["ws"][i] for i in range(12)],
        "PM10": [info["pm10"][i] for i in range(12)],
        "PM2.5": [info["pm25"][i] for i in range(12)],
    })


def score_ventilation(row: pd.Series) -> tuple[float, str]:
    t = float(row["기온"])
    rh = float(row["상대습도"])
    pm10 = float(row["PM10"])
    pm25 = float(row["PM2.5"])
    ws = float(row["풍속"])

    s_pm25 = 100.0 if pm25 <= 15 else max(0.0, 100.0 - (pm25 - 15) * 2.2)
    s_pm10 = 100.0 if pm10 <= 30 else max(0.0, 100.0 - (pm10 - 30) * 1.1)
    s_rh = 100.0 if 40 <= rh <= 60 else max(0.0, 100.0 - abs(rh - 50) * 1.8)
    s_t = 100.0 if 15 <= t <= 24 else max(0.0, 100.0 - min(abs(t - 15), abs(t - 24)) * 5.0)
    s_ws = 100.0 if 1.0 <= ws <= 4.0 else max(30.0, 100.0 - abs(ws - 2.5) * 25.0)

    score = round(s_pm25 * 0.35 + s_pm10 * 0.25 + s_rh * 0.15 + s_t * 0.15 + s_ws * 0.10, 1)
    if pm25 > 75 or pm10 > 150:
        score = min(score, 45.0)

    notes = []
    if pm25 > 35 or pm10 > 80:
        notes.append("미세먼지 주의")
    if rh > 70:
        notes.append("습도 높음")
    if t < 8:
        notes.append("찬 공기 단시간 환기")
    if ws < 1.0:
        notes.append("바람 약함")
    return score, ", ".join(notes) if notes else "환기하기 좋은 조건"


def score_laundry(row: pd.Series) -> tuple[float, str]:
    t = float(row["기온"])
    rh = float(row["상대습도"])
    pm10 = float(row["PM10"])
    pm25 = float(row["PM2.5"])
    ws = float(row["풍속"])

    s_rh = 100.0 if rh <= 45 else max(0.0, 100.0 - (rh - 45) * 2.2)
    s_pm10 = 100.0 if pm10 <= 30 else max(0.0, 100.0 - (pm10 - 30) * 1.0)
    s_pm25 = 100.0 if pm25 <= 15 else max(0.0, 100.0 - (pm25 - 15) * 1.8)
    s_t = 100.0 if 20 <= t <= 30 else max(0.0, 100.0 - min(abs(t - 20), abs(t - 30)) * 4.0)
    s_ws = 100.0 if 1.5 <= ws <= 4.5 else max(35.0, 100.0 - abs(ws - 3.0) * 22.0)

    score = round(s_rh * 0.35 + s_pm10 * 0.20 + s_pm25 * 0.15 + s_t * 0.15 + s_ws * 0.15, 1)
    if rh >= 80:
        score = min(score, 40.0)

    notes = []
    if rh >= 65:
        notes.append("습도가 높아 건조가 더딜 수 있음")
    if pm10 > 80 or pm25 > 35:
        notes.append("먼지 붙을 수 있어 실내 건조 권장")
    if ws < 1.2:
        notes.append("바람이 약해 간격 넓히기")
    return score, ", ".join(notes) if notes else "뽀송하게 마르기 좋은 시간"


if st.session_state.mode is None:
    st.title("🌤️ LifeWeather")
    st.write("지역만 고르면 예보 데이터를 바탕으로 최적 시간대와 점수를 보여드립니다.")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        with st.container(border=True):
            st.markdown("# 🪟")
            st.subheader("환기 적정성 지수")
            st.write("공기질과 온·습도, 바람을 따져 환기하기 좋은 시간을 찾습니다.")
            if st.button("환기 지수 보기", key="btn_vent", type="primary"):
                st.session_state.mode = "vent"
                st.rerun()

    with c2:
        with st.container(border=True):
            st.markdown("# 👕")
            st.subheader("빨래건조 쾌적도 지수")
            st.write("습도와 기온, 바람, 먼지를 따져 빨래가 잘 마르는 시간을 찾습니다.")
            if st.button("빨래건조 지수 보기", key="btn_laundry", type="primary"):
                st.session_state.mode = "laundry"
                st.rerun()
    st.stop()


is_vent = st.session_state.mode == "vent"
title = "🪟 환기 적정성 지수" if is_vent else "👕 빨래건조 쾌적도 지수"

head_l, head_r = st.columns([3, 1])
with head_l:
    st.title(f"🌤️ LifeWeather · {title}")
with head_r:
    st.write("")
    if st.button("← 처음 화면", key="btn_back"):
        st.session_state.mode = None
        st.rerun()

col_region, col_time = st.columns([2, 1])
with col_region:
    region = st.selectbox("지역 선택", list(REGION_INFO.keys()), key="region_select")
with col_time:
    now_hour = datetime.now().hour
    start_hour = st.selectbox(
        "현재 시간",
        options=list(range(24)),
        index=now_hour,
        format_func=lambda h: f"{h:02d}:00",
        key="hour_select",
    )

kma_key = ""
try:
    if "KMA_SERVICE_KEY" in st.secrets:
        kma_key = str(st.secrets["KMA_SERVICE_KEY"]).strip()
except Exception:
    kma_key = ""

df = None
if kma_key:
    try:
        df = fetch_kma_weather(region, kma_key)
    except Exception:
        df = None

if df is None:
    df = build_sample_weather(region, start_hour)
    st.caption("※ 기상청 인증키 미연결 상태라 지역별 예시 예보로 결과를 표시합니다.")
else:
    st.caption("※ 기상청 단기예보 실시간 조회 데이터를 반영했습니다.")

scorer = score_ventilation if is_vent else score_laundry
scored = df.apply(scorer, axis=1)
df["점수"] = [x[0] for x in scored]
df["주의사항"] = [x[1] for x in scored]

best = df.sort_values("점수", ascending=False).iloc[0]

st.subheader("🏆 가장 좋은 시간")
with st.container(border=True):
    m1, m2, m3 = st.columns(3)
    m1.metric("추천 시간", str(best["시간"]))
    m2.metric("쾌적 점수", f"{best['점수']} / 100점")
    m3.metric("기온 · 습도", f"{best['기온']}°C · {best['상대습도']}%")
    st.write(f"**참고:** {best['주의사항']}")

st.subheader("🕒 시간대별 점수")
st.bar_chart(df.set_index("시간")[["점수"]])

st.subheader("📋 시간대별 요약")
st.dataframe(
    df[["시간", "점수", "기온", "상대습도", "풍속", "주의사항"]],
    hide_index=True,
)