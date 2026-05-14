# Streamlit AI 이동 추천 앱

## 실행 방법

1. 압축을 푼 뒤 폴더로 이동합니다.
2. 패키지를 설치합니다.
   ```bash
   pip install -r requirements.txt
   ```
3. `.streamlit/secrets.toml` 파일에 API 키를 넣습니다.
   ```toml
   OPENAI_API_KEY = "YOUR_OPENAI_KEY"
   ORS_API_KEY = "YOUR_OPENROUTESERVICE_KEY"
   ```
4. 실행합니다.
   ```bash
   streamlit run app.py
   ```

## Streamlit Community Cloud에 적용하는 방법

1. GitHub 저장소에 이 파일들을 올립니다.
2. Streamlit Cloud에서 `Create app`을 누르고, 저장소와 브랜치, `app.py` 경로를 지정합니다. Streamlit 문서 기준으로 여기서 저장소와 entrypoint 파일을 선택합니다. citeturn426960view0
3. `Advanced settings`를 열고 `Secrets` 칸에 로컬 `secrets.toml` 내용을 붙여넣습니다. Streamlit은 배포할 때 비밀정보를 `secrets.toml` 대신 앱 설정의 Secrets에 넣는 방식을 안내합니다. citeturn426960view2turn426960view3
4. 저장 후 배포를 기다리면 됩니다. Streamlit 문서는 보통 몇 분 안에 앱이 배포된다고 안내합니다. citeturn426960view0

## 마이크 입력 안내

이 앱은 브라우저에서 바로 녹음하는 `st.audio_input`을 사용합니다. Streamlit 공식 문서에 따르면 이 위젯은 사용자 마이크의 오디오를 받아오고, 기본 샘플레이트는 16000Hz입니다. citeturn347740view0

## 사용자 화면에 코드가 보이나요?

아니요. Streamlit으로 배포하면 사용자는 웹앱 UI만 보게 됩니다. 코드는 GitHub 저장소와 배포 환경에 있고, 화면에는 표시되지 않습니다.
