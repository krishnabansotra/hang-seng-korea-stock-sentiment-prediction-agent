
import os
import json
import urllib.request
import urllib.error
from dotenv import load_dotenv

load_dotenv()

apify_token = os.getenv("APIFY_API_TOKEN")
exa_key = os.getenv("EXA_API_KEY")


def test_apify():
    print("\n[1] Testing Apify...")
    if not apify_token:
        print("FAILED: APIFY_API_TOKEN missing from .env")
        return

    request = urllib.request.Request(
        "https://api.apify.com/v2/users/me",
        headers={"Authorization": f"Bearer {apify_token}"}
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read())
            print("SUCCESS: Apify connected.")
            print("Username:", data.get("data", {}).get("username", "Verified"))
    except urllib.error.HTTPError as e:
        print(f"FAILED: Apify HTTP error {e.code}")
    except Exception as e:
        print("FAILED:", str(e))


def test_exa():
    print("\n[2] Testing Exa...")
    if not exa_key:
        print("FAILED: EXA_API_KEY missing from .env")
        return

    payload = json.dumps({
        "query": "Latest Hong Kong stock market news",
        "type": "auto",
        "numResults": 1
    }).encode("utf-8")

    request = urllib.request.Request(
        "https://api.exa.ai/search",
        data=payload,
        headers={
            "x-api-key": exa_key,
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
            results = data.get("results", [])
            print("SUCCESS: Exa connected.")
            print("Search results received:", len(results))
            if results:
                print("Sample title:", results[0].get("title", "No title"))
    except urllib.error.HTTPError as e:
        print(f"FAILED: Exa HTTP error {e.code}")
        print(e.read().decode("utf-8")[:500])
    except Exception as e:
        print("FAILED:", str(e))


if __name__ == "__main__":
    test_apify()
    test_exa()
