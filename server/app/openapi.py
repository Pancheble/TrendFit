"""OpenAPI를 표준 출력으로 내보낸다. 화면용 타입을 만들 때 쓴다(web의 `npm run api:gen`)."""

import json

from app.main import app

if __name__ == "__main__":
    print(json.dumps(app.openapi(), ensure_ascii=False))
