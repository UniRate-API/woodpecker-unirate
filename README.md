# UniRate Exchange Rates plugin for Woodpecker CI


Fetches today's exchange rates from the [UniRate API](https://unirateapi.com) and writes them to a file in your workspace, so the next steps of the pipeline can use them. Typical uses: a static site (Hugo, Jekyll, Eleventy, Astro, ...) that shows prices in several currencies, a nightly job that commits a rates snapshot, or tests that need realistic rates without calling an API at runtime.

- One API request per run (all rates for the base currency), plus one more if `vat` is on.
- 170+ currencies and common crypto assets. The free UniRate plan covers everything this plugin does.
- The plugin is a single Python script using only the standard library, on a digest-pinned `python:3.13-alpine` image. The API key is never printed.

## Settings

| Settings Name     | Default                 | Description |
| ----------------- | ----------------------- | ----------- |
| `api_key`         | _none_                  | Your UniRate API key. Required. Pass it from a secret with `from_secret`. Free key at [unirateapi.com](https://unirateapi.com). |
| `base`            | `USD`                   | Base currency. |
| `currencies`      | _all_                   | Comma-separated codes to keep, for example `EUR,GBP,JPY`. Empty keeps every currency. |
| `output`          | `exchange-rates.json`   | Output path, relative to the workspace. Folders are created. |
| `format`          | `json`                  | `json` or `csv`. |
| `vat`             | `false`                 | Also write EU standard VAT rates to `eu-vat-rates.json` (or `.csv`) in the same folder. |
| `fail_on_missing` | `true`                  | Fail the step if a code in `currencies` is unknown. With `false`, unknown codes are skipped. |

## Example

Write rates for a static site before building it:

```yaml
steps:
  - name: exchange-rates
    image: unirate/woodpecker-exchange-rates:0.1
    settings:
      api_key:
        from_secret: unirate_api_key
      base: EUR
      currencies: USD,GBP,CHF,JPY
      output: data/rates.json

  - name: build
    image: hugomods/hugo:exts
    commands:
      - hugo --minify
```

`data/rates.json` then looks like this:

```json
{
  "base": "EUR",
  "fetched_at": "2026-12-22T06:00:00Z",
  "source": "https://unirateapi.com",
  "rates": { "CHF": 0.94, "GBP": 0.84, "JPY": 172.9, "USD": 1.07 }
}
```

CSV with VAT rates, once a day from a cron event:

```yaml
steps:
  - name: exchange-rates
    image: unirate/woodpecker-exchange-rates:0.1
    settings:
      api_key:
        from_secret: unirate_api_key
      format: csv
      output: snapshots/rates.csv
      vat: true
    when:
      - event: cron
```

## Development

```sh
python -m unittest discover -s tests            # offline
FORCE_FAIL=1 python -m unittest discover -s tests   # must fail (negative control)
UNIRATE_LIVE=1 UNIRATE_API_KEY=... python -m unittest discover -s tests
docker build -t woodpecker-exchange-rates .
```

Releases: pushing a `v*` tag builds `linux/amd64` + `linux/arm64` images and pushes them to [Docker Hub](https://hub.docker.com/r/unirate/woodpecker-exchange-rates).

## License

MIT
