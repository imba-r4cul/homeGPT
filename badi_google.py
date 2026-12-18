"""Read-only Google Maps Platform lookups. No credentials in URLs or app files."""
import json
import math
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from homegpt_config import setting

def home_location():
    area = setting("HOMEGPT_LOCATION", "").strip()
    if area:
        return area
    try:
        return Path(__file__).with_name("location.local.txt").read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return ""


HOME = home_location()
KEY_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HomeGPT" / "google.key"


def key():
    value = setting("GOOGLE_MAPS_API_KEY", "").strip()
    if value or not KEY_FILE.exists():
        return value
    import win32crypt
    return win32crypt.CryptUnprotectData(KEY_FILE.read_bytes(), None, None, None, 0)[1].decode()


def request(url, token, body=None, fields=None):
    headers = {"X-Goog-Api-Key": token, "Content-Type": "application/json"}
    if fields:
        headers["X-Goog-FieldMask"] = fields
    data = None if body is None else json.dumps(body).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=5) as response:
        return json.load(response)


def place(token, query, near=None):
    body = {"textQuery": query, "languageCode": "en", "pageSize": 1}
    if near:
        body["locationBias"] = {"circle": {"center": near, "radius": 5000}}
    result = request("https://places.googleapis.com/v1/places:searchText", token, body,
                     "places.displayName,places.formattedAddress,places.location,places.attributions")
    if not result.get("places"):
        raise LookupError("no place")
    return result["places"][0]


def weather(token, where, mode):
    loc = where["location"]
    params = {"location.latitude": loc["latitude"], "location.longitude": loc["longitude"],
              "languageCode": "en", "unitsSystem": "METRIC"}
    forecast = mode != "weather"
    endpoint = "forecast/days" if forecast else "currentConditions"
    if forecast:
        params["days"] = 2
    data = request("https://weather.googleapis.com/v1/" + endpoint + ":lookup?" + urlencode(params), token)
    name = where["displayName"]["text"]
    if not forecast:
        desc = data["weatherCondition"]["description"]["text"]
        return f"it's currently {data['temperature']['degrees']:.0f} degrees and {desc.lower()} in {name}."
    tomorrow = mode == "tomorrow"
    day = data["forecastDays"][int(tomorrow)]
    parts = [day.get(k) or {} for k in ("daytimeForecast", "nighttimeForecast")]
    chances = [p.get("precipitation", {}).get("probability", {}) for p in parts]
    chances = [p for p in chances if p.get("percent") is not None]
    when = "tomorrow" if tomorrow else "today"
    answer = (f"{when} in {name}, it'll be around {day['minTemperature']['degrees']:.0f} to "
              f"{day['maxTemperature']['degrees']:.0f} degrees")
    if not chances:
        return answer + "."
    peak = max(chances, key=lambda p: p["percent"])
    percent = peak["percent"]
    kind = {"SNOW": "snow", "SLEET": "sleet", "MIXED": "rain or snow"}.get(peak.get("type"), "rain")
    article = "an" if percent in (8, 11, 18) or 80 <= percent <= 89 else "a"
    answer += f", with {article} {percent} percent chance of {kind}."
    if percent >= 50 and kind == "rain":
        answer += " You might want to bring an umbrella."
    return answer


def lookup(mode, query, area):
    try:
        token = key()
        if not token:
            return "I need a Google Maps API key on the PC before I can check that."
        area = area.strip()
        if area.casefold() in ("", "here", "home", "near me", "nearby", "my location", "current location"):
            area = HOME
            if not area and mode in ("weather", "today", "tomorrow", "nearby", "route"):
                return "Please tell me the city or set HOMEGPT_LOCATION on the PC."
        if mode in ("weather", "today", "tomorrow"):
            result = weather(token, place(token, area), mode)
            return "According to Google Maps, " + result
        if not query.strip():
            return "Which place should I look up?"
        origin = place(token, area)["location"] if mode in ("nearby", "route") else None
        target = place(token, query, origin)
        name = target["displayName"]["text"]
        providers = [a["provider"] for a in target.get("attributions", []) if a.get("provider")]
        source = "Google Maps" + "".join(" and " + p for p in providers)
        if mode != "route":
            return f"{source} lists {name} at {target['formattedAddress']}."
        data = request("https://routes.googleapis.com/directions/v2:computeRoutes", token,
                       {"origin": {"location": {"latLng": origin}},
                        "destination": {"location": {"latLng": target["location"]}},
                        "travelMode": "DRIVE", "routingPreference": "TRAFFIC_AWARE"},
                       "routes.distanceMeters,routes.duration")
        route = data["routes"][0]
        km = route["distanceMeters"] / 1000
        minutes = math.ceil(float(route["duration"].removesuffix("s")) / 60)
        return (f"{source} estimates about {km:.1f} kilometers from {area} to {name}, "
                f"or {minutes} minutes by car.")
    except HTTPError as exc:
        print("Google lookup HTTP", exc.code)
        exc.close()
        if exc.code in (401, 403):
            return "Google denied access. Please check the key, billing and enabled APIs on the PC."
        return "Google couldn't complete the lookup right now."
    except LookupError:
        return "I couldn't find a matching place or result. Could you be more specific?"
    except Exception as exc:
        print("Google lookup:", type(exc).__name__)
        return "I couldn't reach that Google service right now."


if __name__ == "__main__":
    import getpass
    import win32crypt
    token = getpass.getpass("Google Maps Platform API key (hidden, Enter cancels): ").strip()
    if token:
        KEY_FILE.parent.mkdir(exist_ok=True)
        KEY_FILE.write_bytes(win32crypt.CryptProtectData(token.encode(), "HomeGPT", None, None, None, 0))
        print("Saved for this Windows account. Checking the configured area...")
        print(lookup("weather", "", HOME))
