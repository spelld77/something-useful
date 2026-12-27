# VideoDownloader v5

Windows용 영상 다운로더의 재구현 프로젝트입니다. 기존 단일 스크립트에 결합되어 있던 UI, `yt-dlp`, 브라우저 캡처, 기록 기능을 분리해서 구현합니다.

현재 상태는 **12단계 일반 파일 일괄 다운로드까지 구현 완료**입니다. URL 입력, 최고 화질 영상·오디오 선택, 영상 및 일반 파일 일괄 다운로드, 저장 폴더, 정보 확인, 진행률, 취소, 로그인 프로필과 선택적 브라우저 캡처를 한 화면에서 사용할 수 있으며 콘솔 없는 Windows 실행 파일을 제공합니다.

## 가장 쉬운 사용법: GUI

[GUI 배포 ZIP](https://github.com/spelld77/something-useful/releases/download/video-downloader-v0.6.1/VideoDownloader-GUI-v0.6.1-windows.zip)을 압축 해제하고 다음 파일을 더블클릭합니다.

```text
VideoDownloader\VideoDownloader.exe
```

1. 영상 URL을 붙여 넣습니다.
2. `영상 (MP4)` 또는 `오디오 (MP3)`를 선택합니다.
3. 영상은 `최고 화질`, 최대 4K·1440p·1080p·720p 또는 `MP4 호환 우선` 중 하나를 선택합니다.
4. 필요하면 저장 폴더를 변경합니다.
5. `정보 확인` 또는 `다운로드`를 누릅니다.
6. 완료 후 실제 해상도, FPS, 영상·오디오 코덱과 컨테이너를 결과에서 확인합니다.
7. 여러 영상 URL은 `영상 일괄 다운로드` 탭에 한 줄씩 입력합니다.
8. ZIP, PDF, 이미지, 문서나 직접 파일 URL은 `파일 일괄 다운로드` 탭에 한 줄씩 입력합니다.

로그인이 필요한 콘텐츠는 `로그인 브라우저`와 본인 프로필을 선택합니다. 일반 분석으로 영상을 찾지 못하거나 임시 브라우저에서 로그인·재생해야 하는 웹사이트는 `일반 분석 실패 시 브라우저에서 영상 주소 찾기`를 켭니다. 이 기능은 화면 녹화가 아니라 브라우저의 HLS/DASH 네트워크 요청을 찾는 기능이며 DRM은 우회하지 않습니다. YouTube에는 이 캡처 경로를 적용하지 않습니다.

처음부터 웹페이지를 열어 영상을 재생해야 하는 일반 사이트는 `웹 재생으로 다운로드`를 누릅니다. 열린 임시 브라우저에서 재생하고, 광고가 있으면 광고가 끝나 본편이 실제로 시작된 뒤 GUI의 `본편 재생 중`을 누릅니다. 광고가 없는 사이트에서는 영상이 시작되자마자 누르면 됩니다. 이 선택은 현재 단일 작업에만 적용되며 일반 다운로드, Enter, 정보 확인과 일괄 다운로드에는 영향을 주지 않습니다.

브라우저 주소창에 붙여 넣으면 곧바로 파일이 내려오는 URL이 여러 개라면 `파일 일괄 다운로드` 탭을 사용합니다. URL 목록을 붙여 넣거나 TXT로 불러오고 저장 폴더와 동시 다운로드 수 1~4개를 선택합니다. 서버가 제공한 원본 파일을 변환 없이 저장하며, `.part` 부분 파일, 이어받기, 리다이렉트, 파일명 충돌 방지, 무응답 감지와 자동 재시도, 실패 항목 다시 시도와 항목별 진행 상태를 지원합니다. 완료 후 `완료 항목 지우기` 또는 `작업 초기화`로 앱을 재시작하지 않고 다음 목록을 처리할 수 있습니다. 로그인 쿠키나 JavaScript 실행이 필요한 다운로드 페이지는 초기 일반 파일 경로의 지원 대상이 아닙니다.

## v0.6.1 파일 일괄 다운로드 저속 복구

같은 목록에서 입력 주소의 호스트별로 약 5초간 측정한 최고 평균 속도를 기억합니다. 그 속도의 20%를 저속 기준으로 삼고, 기준은 최소 128 KiB/s에서 최대 1 MiB/s까지 적용합니다. 기준 미만으로 30초 이상 지속되면 이어받기가 켜져 있고 서버의 파일 식별 정보와 범위 요청 지원이 확인된 경우 남은 재시도 횟수 안에서 한 번 자동 재연결합니다. 예상 시간이 15초 이내면 전송을 유지합니다.

`전송 기록`에서 연결별 초기 속도, 저속 판정 기준과 재연결 사유를 볼 수 있습니다. 직접 연결을 바꾸려면 전송 중인 행을 클릭하고 `선택 재연결`을 누르세요. 서버가 이어받기를 허용하지 않으면 처음부터 다시 받습니다.

## v0.6.0 파일 일괄 다운로드

- `클립보드 추가`로 한 줄에 하나씩 복사한 주소를 목록에 추가합니다. 중복과 잘못된 주소는 제외합니다. 작업 후 `주소 펼치기`로 입력 목록을 다시 볼 수 있습니다.
- 작업이 끝난 뒤 원하는 행을 클릭해 `선택 다시 받기`를 누르면 해당 주소만 완료 이력을 무시합니다. 같은 이름의 기존 파일은 보존하고 새 파일에 번호를 붙입니다. 우클릭 메뉴에서 원본 주소를 복사하거나 저장 위치를 열 수 있습니다.
- `실패 TXT 저장`은 실패한 주소를 로그인 토큰 등 쿼리 값까지 포함해 원문 그대로 저장합니다. `실패 재시도`는 다른 행을 유지합니다.
- 입력 중인 주소와 미완료 작업, 저장 폴더, 동시 전송 수와 이어받기 설정은 이력 폴더의 `.runtime`에 Windows 사용자 계정으로 암호화해 저장합니다. 앱을 다시 열면 복원된 목록을 검토하고 직접 시작하세요. 만료된 주소는 교체해야 합니다. `작업 초기화`로 복원 정보도 지울 수 있습니다.
- 저장 폴더의 여유 공간을 표시합니다. 작업 종료 후 `임시 파일 관리`에서 부분 파일을 오래된 순으로 확인하고 선택한 항목과 해당 이어받기 정보를 삭제할 수 있습니다.
- `완료 후 대기`에서 절전 또는 PC 종료를 선택할 수 있습니다. 전체 목록 실행에서 한 개 이상 새로 성공하고 실패·취소·경고가 없으면 60초 동안 취소할 수 있는 창이 뜹니다. 선택 재다운로드와 실패 재시도에는 적용되지 않습니다. 전원 설정은 다음 실행에 복원되지 않습니다.

## v0.5.8 파일별 제어와 진행률

- 입력 주소의 호스트가 같으면 순서대로 한 개씩 받습니다. 호스트가 다르면 동시 다운로드 설정(1~4개)까지 함께 받습니다. 리다이렉트 전 주소가 기준입니다.
- 전송 중인 행을 클릭하고 `선택 중지` 또는 `선택 재연결`을 누르세요. 재연결은 이어받기 설정과 서버 지원 여부에 따라 중단 지점 또는 처음부터 시작합니다. 다른 작업은 계속됩니다.
- 전체 크기를 확인하기 전에는 항목별 진행률의 평균을 표시합니다. 모든 크기를 확인하면 건너뛴 파일을 제외한 용량 기준으로 전환합니다. 남은 시간은 현재 속도를 기준으로 추정하며, 전체를 추정할 수 없고 한 개만 전송 중이면 현재 파일의 남은 시간을 표시합니다.
- `전송 기록`에서 수신 지연, 저속, 재시도 사유와 이어받기 위치를 확인할 수 있습니다. 현재 목록의 최근 500줄을 화면에만 보관합니다.
- 이력에서 이번 목록에 포함된 파일만 디스크에 남아 있는지 확인합니다.

## v0.5.6 파일 이어받기와 중지 처리

일괄 다운로드에서 서버가 알려 준 이어받기 범위나 길이가 맞지 않으면 재시도 설정이 0이어도 파일을 처음부터 다시 받습니다. 서버의 파일이 바뀌었을 때는 새 이어받기 정보를 기록하기 전에 이전 부분 파일을 정리합니다. 전체 크기를 알려 주지 않는 서버에서도 전송 중 중지를 누르면 받은 부분을 완료 파일로 처리하지 않습니다.

## v0.5.5 파일 전송 안정성 개선

파일 전송은 설정된 읽기 제한시간(기본 30초)을 지킨 후 재접속합니다.
속도는 최근 약 5초의 전송량으로 표시합니다.
이어받기는 강한 ETag 또는 Last-Modified가 일치해야 하며,
파일 식별 정보가 없으면 처음부터 받아 서로 다른 파일이 섞이는 일을 방지합니다.
전송 중단 재시도와 동시 작업의 저장 공간 계산도 보완했습니다.

## v0.5.4 이력 관리 개선

v0.5.4에서는 영상 일괄 다운로드도 기록된 파일이 실제로 남아 있을 때만 건너뜁니다.
영상은 로그에, 일반 파일은 파일명·상태 칸의 툴팁에 기존 파일 위치가 표시됩니다.
각 일괄 탭의 `다운로드 이력 지우기`로 확인 후 해당 이력을 초기화할 수 있습니다.
영상 이력의 성공·실패 기록은 함께 지워지며 다운로드 파일과 부분 파일은 유지됩니다.
`작업 초기화`는 화면 정리이고, `다운로드 이력 지우기`는 이후 작업의 중복 판단 초기화입니다.

## 개발 환경

- Python 3.12 이상
- `yt-dlp` 실행 파일
- `ffmpeg`와 `ffprobe`
- YouTube JavaScript challenge 처리를 위한 Deno 권장
- Node를 사용할 경우 엔진이 `--js-runtimes node`를 자동 명시

## 시작하기

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item config.example.toml config.toml
.\.venv\Scripts\video-downloader doctor
```

브라우저 캡처 기능도 사용할 경우 선택 의존성을 설치합니다.

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev,browser]"
```

소스에서 GUI를 실행하려면 GUI 선택 의존성을 설치합니다.

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev,browser,gui]"
.\.venv\Scripts\video-downloader-gui.exe
```

## Windows 배포판

개발 환경에서 wheel, Windows ZIP, SHA-256 체크섬을 한 번에 생성합니다.

```powershell
.\.venv\Scripts\python scripts\build_release.py
```

생성 결과는 `dist`에 저장됩니다. ZIP을 새 폴더에 푼 다음 기본 설치는 `install.ps1`, 브라우저 캡처 포함 설치는 `install.ps1 -BrowserCapture`로 실행합니다. 설치 스크립트는 배포 폴더 안에 `.venv`를 만들고 `config.toml`이 없을 때만 예제 설정을 복사합니다. `yt-dlp`, FFmpeg, FFprobe는 시스템에서 별도로 사용할 수 있어야 합니다.

GUI 실행 파일과 GUI 배포 ZIP은 다음 명령으로 생성합니다.

```powershell
.\.venv\Scripts\python -m pip install -e ".[browser,gui,packaging]"
.\.venv\Scripts\python scripts\build_gui_release.py
```

설치하지 않고 확인하려면 다음 명령을 사용할 수 있습니다.

```powershell
$env:PYTHONPATH = "src"
python -m videodownloader doctor
python -m unittest discover -s tests -v
```

## 사용법

```powershell
# 실행 환경 확인
.\.venv\Scripts\video-downloader doctor

# 필수 도구와 핵심 보안·오류 처리 정책 종합 점검
.\.venv\Scripts\video-downloader self-check

# 설치된 버전 확인
.\.venv\Scripts\video-downloader --version

# 다운로드 전 제목, 재생시간, 형식 수 확인
.\.venv\Scripts\video-downloader probe "https://example.com/video"

# 최고 품질 영상+오디오 다운로드 후 MP4 병합
.\.venv\Scripts\video-downloader download --video "https://example.com/video"

# 최대 1080p 또는 H.264/AAC 호환 우선 다운로드
.\.venv\Scripts\video-downloader download --video --quality 1080p "https://example.com/video"
.\.venv\Scripts\video-downloader download --video --quality compatible "https://example.com/video"

# 최고 품질 오디오를 MP3로 변환
.\.venv\Scripts\video-downloader download --audio "https://example.com/video"

# 로그인 권한이 필요한 영상에 사용자가 선택한 Chrome 프로필 사용
.\.venv\Scripts\video-downloader probe --browser chrome --profile "Profile 2" "https://example.com/private-video"
.\.venv\Scripts\video-downloader download --video --browser chrome --profile "Profile 2" "https://example.com/private-video"

# 예제 목록을 복사해 일괄 다운로드
Copy-Item urls.example.txt urls.txt
.\.venv\Scripts\video-downloader batch urls.txt --video

# 완료 이력을 무시하고 다시 처리하거나 작업 간격 변경
.\.venv\Scripts\video-downloader batch urls.txt --audio --no-resume --delay 5

# 실패 목록을 그대로 다시 입력
.\.venv\Scripts\video-downloader batch failed_urls.txt --video

# 직접 추출 실패 시 Chrome 임시 프로필에서 로그인·재생 후 HLS/DASH 감지
.\.venv\Scripts\video-downloader download --video --browser-capture --capture-browser chrome "https://example.com/video-page"
```

기본 저장 위치는 `savedVideo`입니다. 같은 제목의 영상은 영상 ID를 파일명에 포함해 충돌을 피하며, 기존 파일은 기본적으로 덮어쓰지 않습니다.

`download.video_quality` 기본값은 `best`입니다. `2160p`, `1440p`, `1080p`, `720p`는 해당 높이를 넘지 않는 최상 형식을 선택하고, `compatible`은 H.264 영상과 AAC 오디오를 우선합니다. 서로 다른 화질의 일괄 작업은 별도 이력으로 취급합니다. 다운로드가 끝나면 FFprobe로 최종 파일을 다시 읽어 실제 해상도와 코덱을 표시합니다.

`youtube.js_runtime = "auto"`는 Deno, Node, QuickJS 순서로 지원 버전을 선택합니다. 원격 EJS 다운로드는 기본적으로 차단하며 `youtube.remote_ejs = true`를 명시한 경우에만 GitHub 구성요소를 허용합니다. 브라우저 쿠키 역시 `--browser` 또는 `[auth]` 설정으로 사용자가 선택한 경우에만 전달하고 쿠키 값은 출력하지 않습니다.

PO Token이 필요한 경우에는 수동 토큰을 로그나 설정에 저장하지 않고 별도 오류로 안내합니다. 자동 처리가 필요하면 신뢰할 수 있는 PO Token provider 플러그인을 별도 검토해야 합니다.

일괄 처리는 기본적으로 한 번에 한 건씩 실행하고 작업 사이에 2초 대기합니다. GUI는 현재 파일의 순번·진행률과 전체 처리 진행률을 분리해 표시하고, 각 URL의 완료·실패·건너뜀·취소 결과를 즉시 기록합니다. 화면 로그의 원본 URL에서는 사용자 정보, 쿼리와 조각 식별자를 제외합니다. 실패가 있어도 목록 끝까지 처리했다면 전체 진행률은 100%가 되며, 취소 시에는 취소된 현재 항목과 아직 시작하지 않은 항목을 구분합니다. `history.jsonl`에는 URL의 SHA-256 해시, 모드, 결과 파일, 오류 종류와 엔진 버전만 기록합니다. `failed_urls.txt`는 주석으로 실패 시각·이유를 적고 다음 줄에 재입력 가능한 URL을 저장하므로 `batch` 입력 파일로 바로 사용할 수 있습니다. Ctrl+C로 중단하면 현재 하위 프로세스를 종료하고 완료된 이력은 유지합니다.

일반 파일 일괄 다운로드의 기본 저장 위치는 `savedFiles`입니다. 파일명은 서버의 `Content-Disposition`, 최종 URL 경로, MIME 형식 순서로 결정하고 Windows에서 사용할 수 없는 문자와 경로 침범 요소를 제거합니다. 완료 이력에는 URL 원문 대신 해시만 저장하고, 실패한 원본 URL은 GUI가 열린 동안에만 다시 시도 목록으로 보관합니다. HTML 로그인·오류 페이지는 정상 파일로 완료 처리하지 않습니다.

브라우저 자동 폴백은 기본적으로 꺼져 있습니다. 사용자가 `--browser-capture`를 지정했거나 `[browser_capture] enabled = true`로 설정한 경우에만, 먼저 `yt-dlp` 직접 추출을 시도하고 실패한 일반 사이트에 한해 Chrome 또는 Edge를 엽니다. GUI의 명시적 `웹 재생으로 다운로드`는 이 설정과 무관하게 현재 단일 작업에만 적용됩니다. 개인 기본 프로필을 열지 않으며 매번 전용 임시 프로필을 생성합니다. 감지된 미디어 도메인에 속하는 쿠키만 권한을 제한한 임시 Netscape 쿠키 파일로 전달하고 즉시 삭제합니다. YouTube에는 이 우회 경로를 적용하지 않으며 DRM 라이선스 요청, `ContentProtection`, Widevine·PlayReady·FairPlay·SAMPLE-AES 신호가 발견되면 중단합니다.

probe와 다운로드에는 기본 30초 소켓 타임아웃, 전체·조각별 재시도, 재시도 간격이 적용됩니다. `[download]`의 `socket_timeout_seconds`, `retries`, `retry_sleep_seconds`로 조정할 수 있습니다. `self-check`는 외부 영상을 다운로드하지 않고 필수 도구, YouTube JavaScript 구성, URL 안전성, 비밀값 마스킹, 파일명 충돌 방지, 오류 분류, 네트워크 제한을 검사합니다.

## 문서

- [아키텍처 결정](docs/architecture.md)
- [구현 체크리스트](docs/implementation-plan.md)
- [인수 검증 절차](docs/acceptance.md)
- [일반 파일 일괄 다운로드 설계](docs/generic-file-batch-design.md)

## 범위

- 공개 영상과 사용자가 접근 권한을 가진 콘텐츠만 지원
- Widevine, FairPlay 등 DRM 우회는 지원하지 않음
- 쿠키는 필요한 경우에만 사용하고 로그에 기록하지 않음
