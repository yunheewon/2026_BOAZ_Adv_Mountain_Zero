"""더블클릭 실행용 로컬 편집 서버. 외부 주소에 바인딩하지 않는다."""

import json
import socket
import threading
import time
import urllib.request
import webbrowser
from contextlib import closing

import uvicorn


def available_port():
    for port in range(8010, 8020):
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/simulation/editor-info",
                timeout=0.3,
            ) as response:
                payload = json.load(response)
                if isinstance(payload, dict) and payload.get("service") == "forksight-local-editor":
                    return port, True
        except (OSError, ValueError):
            pass
        with closing(socket.socket()) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port, False
    raise RuntimeError("8010~8019 포트를 사용할 수 없습니다")


def main():
    port, existing = available_port()
    url = f"http://127.0.0.1:{port}/editor/"
    if existing:
        webbrowser.open(url)
        print(f"기존 로컬 편집기를 열었습니다: {url}")
        return

    def open_when_ready():
        for _ in range(50):
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/simulation/editor-info",
                    timeout=0.3,
                ):
                    webbrowser.open(url)
                    return
            except OSError:
                time.sleep(0.1)

    print(f"로컬 배치 편집기: {url}")
    print("이 창을 켜 두세요. 종료: Ctrl+C. GitHub에 전송하지 않습니다.")
    threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run("app.simulation_app:app", host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
