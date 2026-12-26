# 제3자 구성 요소 고지

이 저장소에는 아래 구성 요소의 소스나 바이너리를 넣지 않았습니다. 설치하거나 실행할 때 각 배포처에서 내려받으며, 각자의 라이선스를 따릅니다. 라이선스 값은 설치된 패키지의 메타데이터에서 확인했습니다.

## 로컬 랩 이미지

| 구성 요소 | 버전 | 출처 | 라이선스 |
|---|---|---|---|
| OWASP Juice Shop | v20.5.0 (`bkimminich/juice-shop`) | https://github.com/juice-shop/juice-shop | MIT |
| Python 공식 이미지 | `python:3.12-slim` | https://hub.docker.com/_/python | Python은 PSF-2.0. 이미지 안의 Debian 패키지는 각자의 라이선스 |

이미지는 `lab/compose.yaml`에 digest로 고정했으며 수정하지 않고 사용합니다.

## Python 패키지

| 패키지 | 버전 | 라이선스 |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD License |
| fastapi | 0.168.5 | MIT |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pluggy | 1.7.0 | MIT License |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| Pygments | 2.21.1 | BSD-2-Clause |
| pytest | 9.2.0 | MIT |
| starlette | 1.11.2 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.58.0 | BSD-3-Clause |

## 화면에 포함되는 npm 패키지

| 패키지 | 버전 | 라이선스 |
|---|---|---|
| cookie | 1.1.1 | MIT |
| csstype | 3.2.4 | MIT |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| react-router | 7.18.8 | MIT |
| react-router-dom | 7.18.8 | MIT |
| scheduler | 0.28.0 | MIT |
| set-cookie-parser | 2.7.3 | MIT |

빌드와 테스트에만 쓰는 npm 패키지는 `frontend/package-lock.json`에 있으며 MIT, Apache-2.0, MPL-2.0(lightningcss), ISC, BSD-3-Clause입니다.

빌드한 화면(`frontend/dist/`)을 따로 배포하려면 위 패키지의 저작권 고지를 함께 제공해야 합니다.
