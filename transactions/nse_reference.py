import json
from http.cookiejar import CookieJar
from urllib.request import build_opener, HTTPCookieProcessor, Request


class NSEReferenceClient:
    HOME_URL = "https://www.nseindia.com/"
    QUOTE_URL = "https://www.nseindia.com/api/quote-equity"
    USER_AGENT = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )

    def __init__(self, timeout=15):
        self.timeout = timeout
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def _request(self, url):
        request = Request(
            url,
            headers={
                "Accept": "application/json,text/plain,*/*",
                "Accept-Language": "en-US,en;q=0.9",
                "User-Agent": self.USER_AGENT,
                "Referer": self.HOME_URL,
            },
        )
        with self.opener.open(request, timeout=self.timeout) as response:
            return response

    def _request_json(self, url):
        with self._request(url) as response:
            return json.load(response)

    def get_company_name(self, symbol):
        with self._request(self.HOME_URL):
            pass
        payload = self._request_json(
            f"{self.QUOTE_URL}?symbol={symbol.strip().upper()}"
        )
        company_name = payload.get("info", {}).get("companyName")
        if not company_name:
            raise ValueError(f"NSE returned no company name for {symbol}.")
        return company_name.strip()
