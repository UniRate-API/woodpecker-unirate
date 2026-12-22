"""Offline tests. Run: python -m unittest discover -s tests
FORCE_FAIL=1 must fail. UNIRATE_LIVE=1 + UNIRATE_API_KEY runs one live build."""
import importlib.util, io, json, os, pathlib, unittest, urllib.error
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("plugin", ROOT / "plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

RATES = {"base": "USD", "rates": {"EUR": 0.9, "GBP": 0.8, "JPY": 150.5}}
VAT = {"vat_rates": {"DE": {"country_code": "DE", "country_name": "Germany", "vat_rate": 19.0}}}


class Resp(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(json.dumps(body).encode()); self.status = status
    def __enter__(self): return self
    def __exit__(self, *a): return False


def opener(routes, calls):
    def op(req, timeout=None):
        calls.append(req.full_url)
        for k, (st, body) in routes.items():
            if k in req.full_url:
                if st >= 400:
                    raise urllib.error.HTTPError(req.full_url, st, "x", {}, io.BytesIO(json.dumps(body).encode()))
                return Resp(body, st)
        raise AssertionError(req.full_url)
    return op


class T(unittest.TestCase):
    def env(self, **kw):
        e = {"PLUGIN_" + k.upper(): v for k, v in kw.items()}
        return mock.patch.dict(os.environ, e, clear=True)

    def setUp(self):
        self.calls = []
        self.routes = {"/api/rates": (200, RATES), "/api/vat/rates": (200, VAT)}
        self.op = opener(self.routes, self.calls)

    def test_force_fail(self):
        if os.environ.get("FORCE_FAIL") == "1":
            self.fail("negative control")

    def test_json_all(self):
        with self.env(api_key="k"):
            files = plugin.build(self.op)
        doc = json.loads(files["exchange-rates.json"])
        self.assertEqual(doc["base"], "USD")
        self.assertEqual(doc["rates"], {"EUR": 0.9, "GBP": 0.8, "JPY": 150.5})
        self.assertIn("api_key=k", self.calls[0])
        self.assertNotIn("k", json.dumps(doc["rates"]))

    def test_subset_csv_and_vat(self):
        with self.env(api_key="k", currencies="eur, usd", format="csv", output="data/fx.csv", vat="true"):
            files = plugin.build(self.op)
        self.assertEqual(files["data/fx.csv"].splitlines()[1:3][0].split(",")[:3], ["USD", "EUR", "0.9"])
        self.assertIn("USD,USD,1.0", files["data/fx.csv"])
        self.assertIn("DE,Germany,19.0", files["data/eu-vat-rates.csv"])

    def test_missing_currency(self):
        with self.env(api_key="k", currencies="EUR,XYZ"):
            with self.assertRaisesRegex(plugin.PluginError, "unknown currencies: XYZ"):
                plugin.build(self.op)
        with self.env(api_key="k", currencies="EUR,XYZ", fail_on_missing="false"):
            self.assertEqual(json.loads(plugin.build(self.op)["exchange-rates.json"])["rates"], {"EUR": 0.9})

    def test_validation(self):
        for kw, msg in ((dict(), "api_key is required"), (dict(api_key="k", base="$$"), "not a currency"),
                        (dict(api_key="k", format="xml"), "json or csv"), (dict(api_key="k", output="../x.json"), "inside the workspace"),
                        (dict(api_key="k", output="/etc/x"), "inside the workspace")):
            with self.env(**kw):
                with self.assertRaisesRegex(plugin.PluginError, msg):
                    plugin.build(self.op)
        self.assertEqual(self.calls, [])

    def test_http_errors(self):
        for st, msg in ((401, "rejected the API key"), (404, "nope"), (429, "rate limit"), (503, "status 503")):
            self.routes["/api/rates"] = (st, {"error": "nope"})
            with self.env(api_key="k"):
                with self.assertRaisesRegex(plugin.PluginError, msg):
                    plugin.build(self.op)

    def test_main_writes_and_exit_codes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, self.env(api_key="k", output="out/r.json"), \
                mock.patch.object(plugin, "build", lambda: {os.path.join(d, "out/r.json"): "{}\n"}):
            self.assertEqual(plugin.main(), 0)
            self.assertTrue(os.path.exists(os.path.join(d, "out/r.json")))
        with self.env():
            self.assertEqual(plugin.main(), 1)

    @unittest.skipUnless(os.environ.get("UNIRATE_LIVE") == "1", "live")
    def test_live(self):
        with mock.patch.dict(os.environ, {"PLUGIN_API_KEY": os.environ["UNIRATE_API_KEY"], "PLUGIN_CURRENCIES": "EUR,GBP", "PLUGIN_VAT": "true"}):
            files = plugin.build()
        self.assertGreater(json.loads(files["exchange-rates.json"])["rates"]["EUR"], 0)
        self.assertIn("DE", json.loads(files["eu-vat-rates.json"])["vat_rates"])


if __name__ == "__main__":
    unittest.main()
