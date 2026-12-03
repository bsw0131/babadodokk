# 바둑 연습실

[게임 열기](https://babadodokk.vercel.app/)

대국 중 컴퓨터 응수가 끝난 뒤 또는 대국이 끝난 뒤 **복기**를 누릅니다. 슬라이더와 이전·다음 버튼으로 현재 대국을 살펴볼 수 있습니다. 새 대국을 시작하거나 페이지를 새로고침하면 기록이 초기화됩니다.

## KataGo 분석 서버 연결

복기는 서버 없이 작동합니다. **KataGo 분석** 버튼은 Vercel의 `/api/analyze`를 통해 별도 분석 서버에 현재 복기 위치의 기보를 보냅니다.

1. 항상 켜 둘 서버에 [KataGo 바이너리, 모델 및 분석 설정](https://github.com/lightvector/KataGo/blob/master/docs/Analysis_Engine.md)을 준비합니다.
2. 그 서버에서 `KATAGO_CONFIG`와 `KATAGO_MODEL`을 파일 경로로 설정합니다. KataGo가 PATH에 없으면 `KATAGO_BINARY`도 설정합니다. 충분히 긴 임의 문자열을 `KATAGO_ANALYSIS_TOKEN`으로 설정한 뒤 `python tools/katago_bridge.py`를 실행합니다.
3. HTTPS 역방향 프록시에서 공개 경로 `/analyze`를 브리지의 `127.0.0.1:8080/analyze`에 연결합니다. 공개 서비스에 적용할 요청 빈도 제한은 프록시에서 설정할 수 있습니다.
4. Vercel 프로젝트의 Production 환경에 `KATAGO_ANALYSIS_URL`(HTTPS 주소와 `/analyze` 경로 포함)과 동일한 `KATAGO_ANALYSIS_TOKEN`을 등록하고 재배포합니다.

브리지는 요청마다 KataGo 프로세스를 실행하므로 모델 시작 시간과 한 판 분석 시간이 합쳐 16초 내에 끝나는 호스트가 필요합니다. 토큰은 분석 서버와 Vercel에만 보관합니다.
