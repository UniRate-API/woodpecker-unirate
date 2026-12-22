#!/usr/bin/env python3
"""Woodpecker CI plugin: write current UniRate exchange rates to a file.

Settings arrive as PLUGIN_* environment variables (Woodpecker's convention):

  PLUGIN_API_KEY     UniRate API key (required; pass it with from_secret)
  PLUGIN_BASE        base currency, default USD
  PLUGIN_CURRENCIES  comma-separated target codes; empty = every currency
  PLUGIN_OUTPUT      output path relative to the workspace, default exchange-rates.json
  PLUGIN_FORMAT      json (default) or csv
  PLUGIN_VAT         true = also write EU VAT rates next to it (eu-vat-rates.json/.csv)
  PLUGIN_FAIL_ON_MISSING  true (default) = fail if a requested currency is unknown

Only the Python standard library is used. The key is never printed.
"""

import csv
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

VERSION = "0.1.0"
API_BASE = os.environ.get("UNIRATE_API_BASE", "https://api.unirateapi.com")
CODE = re.compile(r"^[A-Z0-9_]{1,12}$")


class PluginError(Exception):
    pass


def setting(name, default=""):
    value = os.environ.get("PLUGIN_" + name.upper())
    return default if value is None or value.strip() == "" else value.strip()


def truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def codes(value):
    out = []
    for part in re.split(r"[\s,;]+", value or ""):
        part = part.strip().upper()
        if not part:
            continue
        if not CODE.match(part):
            raise PluginError("not a currency code: %r" % part)
        if part not in out:
            out.append(part)
    return out


def get(path, params, api_key, opener=urllib.request.urlopen):
    query = dict(params, api_key=api_key)
    url = API_BASE + path + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "unirate-woodpecker/" + VERSION})
    try:
        with opener(req, timeout=30) as resp:
            status, body = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read() if e.fp else b""
    except Exception as e:
        raise PluginError("could not reach UniRate: %s" % e.__class__.__name__)
    try:
        root = json.loads(body.decode("utf-8") or "{}")
    except ValueError:
        root = None
    if status == 401:
        raise PluginError("UniRate rejected the API key (401). Check the api_key secret.")
    if status == 404:
        raise PluginError((root or {}).get("error") or "currency not found (404)")
    if status == 429:
        raise PluginError("UniRate rate limit reached (429). Try again later.")
    if status != 200 or not isinstance(root, dict):
        raise PluginError("UniRate answered with status %d" % status)
    return root


def build(opener=urllib.request.urlopen):
    api_key = setting("api_key")
    if not api_key:
        raise PluginError("api_key is required (settings: api_key: from_secret: unirate_api_key)")
    base = setting("base", "USD").upper()
    if not CODE.match(base):
        raise PluginError("not a currency code: %r" % base)
    wanted = codes(setting("currencies"))
    fmt = setting("format", "json").lower()
    if fmt not in ("json", "csv"):
        raise PluginError("format must be json or csv")
    output = setting("output", "exchange-rates." + fmt)
    if os.path.isabs(output) or ".." in output.replace("\\", "/").split("/"):
        raise PluginError("output must be a path inside the workspace")

    root = get("/api/rates", {"from": base}, api_key, opener)
    rates = {}
    for code, value in (root.get("rates") or {}).items():
        try:
            rates[str(code).upper()] = float(value)
        except (TypeError, ValueError):
            continue
    if not rates:
        raise PluginError("UniRate returned no rates")
    if wanted:
        missing = [c for c in wanted if c not in rates and c != base]
        if missing and truthy(setting("fail_on_missing", "true")):
            raise PluginError("unknown currencies: " + ", ".join(missing))
        rates = {c: (1.0 if c == base else rates[c]) for c in wanted if c in rates or c == base}

    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    files = {output: render_rates(fmt, base, rates, stamp)}
    if truthy(setting("vat", "false")):
        vat = get("/api/vat/rates", {}, api_key, opener).get("vat_rates") or {}
        vat_path = os.path.join(os.path.dirname(output), "eu-vat-rates." + fmt)
        files[vat_path] = render_vat(fmt, vat, stamp)
    return files


def render_rates(fmt, base, rates, stamp):
    if fmt == "json":
        doc = {"base": base, "fetched_at": stamp, "source": "https://unirateapi.com", "rates": dict(sorted(rates.items()))}
        return json.dumps(doc, indent=2) + "\n"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["base", "currency", "rate", "fetched_at"])
    for code, rate in sorted(rates.items()):
        w.writerow([base, code, repr(rate), stamp])
    return buf.getvalue()


def render_vat(fmt, vat, stamp):
    rows = sorted((v for v in vat.values() if isinstance(v, dict)), key=lambda r: str(r.get("country_code")))
    if fmt == "json":
        return json.dumps({"fetched_at": stamp, "source": "https://unirateapi.com",
                           "vat_rates": {r["country_code"]: r for r in rows}}, indent=2) + "\n"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["country_code", "country_name", "vat_rate", "fetched_at"])
    for r in rows:
        w.writerow([r.get("country_code"), r.get("country_name"), r.get("vat_rate"), stamp])
    return buf.getvalue()


def main():
    try:
        files = build()
        for path, text in files.items():
            folder = os.path.dirname(path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            print("unirate: wrote %s (%d bytes)" % (path, len(text.encode("utf-8"))))
    except PluginError as e:
        print("unirate: error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
