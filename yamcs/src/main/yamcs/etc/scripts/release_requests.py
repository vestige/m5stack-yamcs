"""通信の確認が成功したあと、計画済みのミッション要求を1件 Queues に入れる。"""

import json
import os
import sys
import urllib.error
import urllib.request


def main():
    url = os.environ.get("MISSION_API_URL", "http://localhost:8095").rstrip("/")
    request = urllib.request.Request(url + "/requests:release", data=b"{}",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read())
        print(result["message"])
    except urllib.error.HTTPError as error:
        sys.exit(json.loads(error.read()).get("message", str(error)))
    except (urllib.error.URLError, TimeoutError) as error:
        sys.exit(f"ミッション要求サービスにつながりません: {error}")


if __name__ == "__main__":
    main()
