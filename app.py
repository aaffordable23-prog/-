
import os
import re
import json
import math
from copy import deepcopy

import requests
import folium
import streamlit as st
from openai import OpenAI
from streamlit_folium import st_folium

# =========================
# Page
# =========================
st.set_page_config(
    page_title="AI 이동 추천",
    page_icon="🚇",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
      .stApp { background: #f7f9fc; }
      .block-container { padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1100px; }
      .hero {
        background: white;
        border: 1px solid #e8edf3;
        border-radius: 24px;
        padding: 28px;
        box-shadow: 0 6px 22px rgba(17,24,39,0.05);
        margin-bottom: 18px;
      }
      .title {
        font-size: 2.1rem;
        font-weight: 800;
        color: #111827;
        margin-bottom: 0.3rem;
      }
      .subtitle {
        font-size: 1rem;
        color: #6b7280;
        line-height: 1.6;
      }
      .card {
        background: white;
        border: 1px solid #e8edf3;
        border-radius: 22px;
        padding: 20px;
        box-shadow: 0 6px 22px rgba(17,24,39,0.05);
        height: 100%;
      }
      .result {
        background: #fff;
        border: 1px solid #e8edf3;
        border-radius: 18px;
        padding: 16px;
        box-shadow: 0 6px 22px rgba(17,24,39,0.05);
      }
      .muted { color: #6b7280; font-size: 0.95rem; }
      .stButton > button {
        border-radius: 14px;
        padding: 0.7rem 1rem;
        font-weight: 700;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# =========================
# Secrets / Client
# =========================
OPENAI_API_KEY = st.secrets.get("OPENAI_API_KEY", os.getenv("OPENAI_API_KEY", "")).strip()
ORS_API_KEY = st.secrets.get("ORS_API_KEY", os.getenv("ORS_API_KEY", "")).strip()

client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

if not OPENAI_API_KEY:
    st.warning("OPENAI_API_KEY가 없습니다. Streamlit Secrets 또는 환경변수로 넣어주세요.")
if not ORS_API_KEY:
    st.info("ORS_API_KEY가 없습니다. 지도 경로 비교는 제한될 수 있습니다.")

# =========================
# State
# =========================
DEFAULT_STATE = {
    "origin": "",
    "destination": "",
    "priority": "",
    "mobility": "",
    "additional_priority": [],
    "notes": [],
    "summary": "",
    "raw_transcript": "",
    "route_compare": {},
    "route_conclusion": "",
    "external_data": {},
}

if "user_state" not in st.session_state:
    st.session_state.user_state = deepcopy(DEFAULT_STATE)

# =========================
# Helpers
# =========================
def safe_openai():
    return client is not None

def extract_json_text(text: str) -> str:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return match.group(0) if match else text.strip()

def merge_state(base, new_data):
    merged = deepcopy(base)
    for key, value in new_data.items():
        if value in [None, "", []]:
            continue
        if key in ["additional_priority", "notes"]:
            if not isinstance(value, list):
                value = [value]
            merged.setdefault(key, [])
            for item in value:
                if item not in merged[key]:
                    merged[key].append(item)
        else:
            merged[key] = value
    return merged

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

# =========================
# AI
# =========================
def parse_text_to_state(text: str) -> dict:
    if not safe_openai():
        return {"summary": text, "notes": ["OpenAI API 키가 없어 자동 분석을 생략했습니다."]}

    prompt = f"""
아래 사용자 입력을 JSON으로만 정리해줘.
출발지(origin), 도착지(destination), 우선순위(priority), 이동형태(mobility), 추가 조건(notes)를 추출해줘.

사용자 입력:
{text}

반드시 JSON만 출력:
{{
  "origin": "",
  "destination": "",
  "priority": "",
  "mobility": "",
  "additional_priority": [],
  "notes": [],
  "summary": ""
}}
"""
    try:
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        raw = res.choices[0].message.content
        return json.loads(extract_json_text(raw))
    except Exception:
        return {"summary": text, "notes": ["입력 분석 실패"]}

def fix_place_with_gpt(text: str) -> str:
    if not text or not safe_openai():
        return text
    prompt = f"""
다음은 음성인식 결과야. 장소명 오타만 자연스럽게 수정해줘.
문장:
{text}
수정된 문장만 출력해줘.
"""
    try:
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        return res.choices[0].message.content.strip()
    except Exception:
        return text

def transcribe_audio_file(audio_file) -> str:
    if not safe_openai():
        return ""
    try:
        result = client.audio.transcriptions.create(
            model="gpt-4o-mini-transcribe",
            file=audio_file,
        )
        return result.text
    except Exception as e:
        st.error(f"음성 인식 실패: {e}")
        return ""

# =========================
# External Data
# =========================
def geocode_place(place_text: str):
    if not place_text:
        return None
    headers = {"User-Agent": "AI-Navigation-Project/1.0"}
    params = {"q": place_text, "format": "jsonv2", "limit": 1, "countrycodes": "kr"}
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search", params=params, headers=headers, timeout=20)
        items = r.json()
        if not items:
            return None
        item = items[0]
        return {"display_name": item["display_name"], "lat": float(item["lat"]), "lon": float(item["lon"])}
    except Exception:
        return None

def request_route(start_lat, start_lon, end_lat, end_lon, profile="foot-walking"):
    if not ORS_API_KEY:
        return None
    url = f"https://api.openrouteservice.org/v2/directions/{profile}/geojson"
    headers = {
        "Authorization": ORS_API_KEY,
        "Accept": "application/json, application/geo+json",
        "Content-Type": "application/json; charset=utf-8",
    }
    body = {"coordinates": [[float(start_lon), float(start_lat)], [float(end_lon), float(end_lat)]], "instructions": False}
    try:
        r = requests.post(url, json=body, headers=headers, timeout=60)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None

def parse_route_summary(route_json):
    try:
        if not route_json or not route_json.get("features"):
            return None
        feature = route_json["features"][0]
        props = feature.get("properties", {})
        summary = props.get("summary", {})
        coords = feature.get("geometry", {}).get("coordinates", [])
        if not coords:
            return None
        return {
            "distance_km": round(summary.get("distance", 0) / 1000, 2),
            "duration_min": round(summary.get("duration", 0) / 60, 1),
            "geometry": coords,
        }
    except Exception:
        return None

def fetch_bike_rows_from_url():
    try:
        r = requests.get("http://openapi.seoul.go.kr:8088/6f716341476c656834317752714d74/json/bikeList/1/1000/", timeout=30)
        payload = r.json()
        for value in payload.values():
            if isinstance(value, dict) and "row" in value:
                return value["row"]
    except Exception:
        pass
    return []

def find_nearby_bike_stations(stations, lat, lon, radius_km=1.2):
    nearby = []
    for s in stations:
        try:
            s_lat = float(s["stationLatitude"])
            s_lon = float(s["stationLongitude"])
        except Exception:
            continue
        dist = haversine_km(lat, lon, s_lat, s_lon)
        if dist <= radius_km:
            nearby.append({
                "name": s.get("stationName", ""),
                "distance_km": round(dist, 2),
                "bike_count": s.get("parkingBikeTotCnt", ""),
            })
    nearby.sort(key=lambda x: x["distance_km"])
    return nearby[:5]

def compare_routes(user_state):
    origin_text = user_state.get("origin", "")
    destination_text = user_state.get("destination", "")
    mobility = (user_state.get("mobility") or user_state.get("priority") or "").lower()

    if not origin_text or not destination_text:
        return None

    origin = geocode_place(origin_text)
    destination = geocode_place(destination_text)
    if not origin or not destination:
        return None

    result = {"origin_geocode": origin, "destination_geocode": destination}

    if any(k in mobility for k in ["자전거", "따릉이", "bike"]):
        profiles = [("bike", "cycling-regular")]
    elif any(k in mobility for k in ["자동차", "차", "택시"]):
        profiles = [("car", "driving-car")]
    elif "도보" in mobility or "걷" in mobility:
        profiles = [("walking", "foot-walking")]
    else:
        profiles = [("walking", "foot-walking"), ("bike", "cycling-regular"), ("car", "driving-car")]

    for key, profile in profiles:
        route_json = request_route(origin["lat"], origin["lon"], destination["lat"], destination["lon"], profile)
        parsed = parse_route_summary(route_json)
        if parsed:
            result[key] = parsed

    if any(k in mobility for k in ["자전거", "따릉이", "bike"]):
        bike_rows = fetch_bike_rows_from_url()
        result["bike_share"] = {
            "origin_station": find_nearby_bike_stations(bike_rows, origin["lat"], origin["lon"]),
            "destination_station": find_nearby_bike_stations(bike_rows, destination["lat"], destination["lon"]),
        }

    return result

def generate_route_conclusion(user_state):
    if not safe_openai():
        return "OpenAI API 키가 없어 자동 결론 생성을 생략했습니다."
    prompt = f"""
사용자의 이동 조건과 경로 비교 결과를 보고 최적 경로를 짧고 보기 쉽게 추천해줘.

사용자 상태:
{json.dumps(user_state, ensure_ascii=False)}

형식:
1. 추천 경로
2. 추천 이유
3. 주의사항
4. 최종 한줄 결론
"""
    try:
        res = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        return res.choices[0].message.content.strip()
    except Exception as e:
        return f"결론 생성 실패: {e}"

def create_route_map(compare_data):
    origin = compare_data.get("origin_geocode") if compare_data else None
    destination = compare_data.get("destination_geocode") if compare_data else None

    center = [37.5665, 126.9780]
    if origin and destination:
        center = [(origin["lat"] + destination["lat"]) / 2, (origin["lon"] + destination["lon"]) / 2]

    m = folium.Map(location=center, zoom_start=13, tiles="cartodbpositron")

    if origin:
        folium.Marker([origin["lat"], origin["lon"]], popup="출발지", tooltip="출발지", icon=folium.Icon(color="green", icon="play")).add_to(m)
    if destination:
        folium.Marker([destination["lat"], destination["lon"]], popup="도착지", tooltip="도착지", icon=folium.Icon(color="red", icon="flag")).add_to(m)

    for key in ["walking", "bike", "car"]:
        route = compare_data.get(key) if compare_data else None
        if route and route.get("geometry"):
            coords = [(lat, lon) for lon, lat in route["geometry"]]
            folium.PolyLine(coords, weight=5, opacity=0.9).add_to(m)

    if origin and destination:
        m.fit_bounds([[origin["lat"], origin["lon"]], [destination["lat"], destination["lon"]]])
    return m

# =========================
# UI
# =========================
st.markdown(
    """
    <div class="hero">
      <div class="title">AI 이동 추천</div>
      <div class="subtitle">
        출발지와 도착지, 그리고 원하는 조건을 입력하면 경로를 분석해 가장 적합한 이동 방법을 보여줍니다.
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

left, right = st.columns([1, 1], gap="large")

with left:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.subheader("입력")
    mode = st.radio("입력 방식", ["텍스트", "마이크"], horizontal=True, label_visibility="visible")

    origin = st.text_input("출발지", placeholder="예: 강남역")
    destination = st.text_input("도착지", placeholder="예: 서울역")
    priority = st.selectbox("우선순위", ["최단 시간", "최소 환승", "최소 도보", "편의성", "저렴한 비용"])
    mobility = st.selectbox("이동 형태", ["일반", "도보", "자전거", "따릉이", "버스/지하철", "자동차", "복합"])

    extra_text = ""
    audio_value = None

    if mode == "텍스트":
        extra_text = st.text_area(
            "추가 조건",
            height=130,
            placeholder="예: 계단이 적은 경로로, 도보는 10분 이하로, 휠체어 이동이 편한 곳으로",
        )
    else:
        st.caption("마이크 접근 권한을 허용하면 여기서 바로 녹음할 수 있습니다.")
        audio_value = st.audio_input("마이크로 녹음", sample_rate=16000)
        extra_text = st.text_area("추가 메모", height=100, placeholder="음성만으로 부족한 조건을 적어주세요.")

    run = st.button("경로 추천", use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

with right:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.subheader("미리보기")
    st.markdown(
        '<div class="muted">버튼을 누르면 AI가 조건을 정리하고, 가능한 경우 경로와 지도를 표시합니다.</div>',
        unsafe_allow_html=True,
    )
    st.markdown('</div>', unsafe_allow_html=True)

if run:
    st.session_state.user_state = deepcopy(DEFAULT_STATE)

    if mode == "마이크":
        if audio_value is None:
            st.warning("마이크로 음성을 녹음해주세요.")
            st.stop()
        with st.spinner("음성을 텍스트로 바꾸는 중..."):
            transcript = transcribe_audio_file(audio_value)
            transcript = fix_place_with_gpt(transcript)
        parsed = parse_text_to_state(transcript)
        st.session_state.user_state = merge_state(st.session_state.user_state, parsed)
        st.session_state.user_state["raw_transcript"] = transcript
        if extra_text.strip():
            st.session_state.user_state["notes"].append(extra_text.strip())
        st.session_state.user_state["summary"] = transcript
        st.info(f"음성 인식 결과: {transcript}")
    else:
        combined = " | ".join([x for x in [origin, destination, priority, mobility, extra_text] if x])
        parsed = parse_text_to_state(combined)
        st.session_state.user_state = merge_state(st.session_state.user_state, parsed)
        if extra_text.strip():
            st.session_state.user_state["notes"].append(extra_text.strip())

    if origin:
        st.session_state.user_state["origin"] = origin
    if destination:
        st.session_state.user_state["destination"] = destination
    st.session_state.user_state["priority"] = priority
    st.session_state.user_state["mobility"] = mobility

    st.markdown("### 입력 요약")
    st.info(
        st.session_state.user_state.get("summary")
        or st.session_state.user_state.get("raw_transcript")
        or "입력 내용이 없습니다."
    )

    with st.spinner("경로를 분석하는 중..."):
        compare_data = compare_routes(st.session_state.user_state)
        st.session_state.user_state["route_compare"] = compare_data or {}
        conclusion = generate_route_conclusion(st.session_state.user_state)
        st.session_state.user_state["route_conclusion"] = conclusion

    st.markdown("### 결과")
    if compare_data:
        c1, c2, c3 = st.columns(3)
        walk = compare_data.get("walking")
        bike = compare_data.get("bike")
        car = compare_data.get("car")

        with c1:
            st.markdown('<div class="result">', unsafe_allow_html=True)
            st.write("**도보**")
            if walk:
                st.write(f"거리: {walk['distance_km']} km")
                st.write(f"시간: {walk['duration_min']} 분")
            else:
                st.write("경로 없음")
            st.markdown('</div>', unsafe_allow_html=True)

        with c2:
            st.markdown('<div class="result">', unsafe_allow_html=True)
            st.write("**자전거**")
            if bike:
                st.write(f"거리: {bike['distance_km']} km")
                st.write(f"시간: {bike['duration_min']} 분")
            else:
                st.write("경로 없음")
            st.markdown('</div>', unsafe_allow_html=True)

        with c3:
            st.markdown('<div class="result">', unsafe_allow_html=True)
            st.write("**자동차**")
            if car:
                st.write(f"거리: {car['distance_km']} km")
                st.write(f"시간: {car['duration_min']} 분")
            else:
                st.write("경로 없음")
            st.markdown('</div>', unsafe_allow_html=True)

        if compare_data.get("bike_share"):
            st.markdown("### 따릉이 대여소")
            bs = compare_data["bike_share"]
            cols = st.columns(2)
            with cols[0]:
                st.write("출발지 근처")
                for s in bs.get("origin_station", []):
                    st.write(f"- {s['name']} | {s['distance_km']}km | {s['bike_count']}대")
            with cols[1]:
                st.write("도착지 근처")
                for s in bs.get("destination_station", []):
                    st.write(f"- {s['name']} | {s['distance_km']}km | {s['bike_count']}대")

        st.markdown("### 추천 결론")
        st.markdown(f'<div class="result">{conclusion.replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)

        st.markdown("### 지도")
        st_folium(create_route_map(compare_data), width=1000, height=540)
    else:
        st.error("출발지/도착지 확인 또는 API 키를 점검해주세요.")
