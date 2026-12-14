"""No service, key or Mac necessary: exercise the request and response formats."""
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from thai_ocr import live


def reply(text, **extra):
    body = dict(choices=[dict(message=dict(content=text), finish_reason="stop")], **extra)
    response = io.BytesIO(json.dumps(body).encode())
    response.status = 200
    return response


def stream(text, finish="stop"):
    body = dict(choices=[dict(delta=dict(content=text), finish_reason=finish)])
    response = io.BytesIO(b"data: " + json.dumps(body).encode() + b"\n\ndata: [DONE]\n")
    response.status = 200
    return response


def layout(text):
    return json.dumps([dict(bbox=[0, 0, 10, 10], text=text)])


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.opener = Mock()
        for obj, name, value in [(live.render, "image_for", b"image"),
                                 (live.render, "measure_pages", {1: 0.9}),
                                 (live.render, "direction_pages", {1: 0.2}),
                                 (live.http, "opener_for", self.opener)]:
            p = patch.object(obj, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.reserve = Mock()

    def read(self, system, *responses):
        self.opener.open.side_effect = responses
        result = live.recognize(Path("demo.pdf"), system, "fake", self.reserve)
        self.assertEqual(len(result[1]), self.reserve.call_count)
        self.assertEqual(self.opener.open.call_count, self.reserve.call_count)
        self.assertNotIn("fake", str(result[1]))
        return result

    def test_flash_retry_same_image_and_google_only(self):
        args = dict(model=live.MODEL, provider="Google", usage={"cost": 0.002})
        text, meta = self.read("flash-lite", reply("", **args), reply("ok", **args))
        self.assertEqual(text, "ok")
        self.assertEqual([m["state"] for m in meta], ["retry", "accepted"])
        self.assertEqual([m["rotate"] for m in meta], [90, 90])
        self.assertEqual(sum(m["cost_usd"] for m in meta), 0.004)
        a, b = (c.args[0].data for c in self.opener.open.call_args_list)
        self.assertEqual(a, b)
        self.assertEqual(json.loads(a)["provider"], dict(zdr=True, allow_fallbacks=False,
                         data_collection="deny", only=["google-vertex", "google-ai-studio"]))

    def test_flash_stops_on_wrong_route(self):
        text, meta = self.read("flash-lite", reply("private", model=live.MODEL, provider="other"))
        self.assertEqual((text, meta[0]["state"]), ("", "stop"))
        self.assertNotIn("private", str(meta))

    def test_flash_max_two(self):
        _, meta = self.read("flash-lite", OSError("private"), OSError("private"))
        self.assertEqual(len(meta), 2)
        self.assertNotIn("private", str(meta))

    def test_registered_qwen_check_does_not_change_text(self):
        text, meta = self.read("registered", stream(layout("amount 42")), stream("amount 43"))
        self.assertEqual(text, "amount 42")
        self.assertEqual([m["reader"] for m in meta], ["primary", "second"])
        self.assertEqual(meta[-1]["numbers"], {"confirmed": 0, "primary_only": 1, "second_only": 1})

    def test_typhoon_half_recovery(self):
        text, meta = self.read("typhoon", *(stream("broken") for _ in range(4)),
                               stream(layout("top\noverlap")), stream(layout("overlap\nend")))
        self.assertEqual(text, "top\noverlap\nend")
        self.assertEqual([m["part"] for m in meta][-2:], ["top", "bottom"])
        self.assertEqual(len(meta), 6)

    def test_optimized_disagreement_triggers_high_resolution(self):
        for system, qwen in [("optimized-qwen4", "qwen4-35b-a3b"), ("optimized", "qwen3.8-27b-fp8")]:
            with self.subTest(system=system):
                self.opener.reset_mock()
                self.reserve.reset_mock()
                text, meta = self.read(system, reply("a 1 b 2 c 3"), reply("d 4 e 5 f 6", model=qwen),
                                       reply("a 1 b 2 c 3", model=qwen), reply("a 1 b 2 c 3"))
                self.assertTrue(text)
                self.assertEqual([m["long_side"] for m in meta], [1680, 1680, 2380, 2380])
                expected = ["typhoon-ocr2-2b", qwen, qwen, "typhoon-ocr2-2b"]
                self.assertEqual([m["model"] for m in meta], expected)
                self.assertEqual([json.loads(c.args[0].data)["model"] for c in self.opener.open.call_args_list],
                                 expected)

    def test_qwen4_rejects_original_model_response(self):
        text, meta = self.read("optimized-qwen4", reply("amount 42"), reply("amount 42", model="qwen3.8-27b-fp8"))
        self.assertEqual((text, meta[-1]["state"]), ("", "stop"))

    def test_no_send_without_reservation(self):
        self.reserve.side_effect = RuntimeError("cap")
        with self.assertRaisesRegex(RuntimeError, "cap"):
            self.read("registered")
        self.opener.open.assert_not_called()

    def test_registered_stops_on_auth_failure(self):
        failure = live.http.urllib.error.HTTPError("https://example.org", 403, "private", {}, io.BytesIO())
        text, meta = self.read("registered", failure)
        self.assertEqual((text, meta[0]["state"], meta[0]["http_status"]), ("", "stop", 403))
        self.assertNotIn("private", str(meta))

    def test_requests_match_uc012_reference(self):
        """Synthetic request bodies compared byte-for-byte with the original adapters."""
        import hashlib
        requests = []
        config = live.CONFIG
        for rung in [None] + config["retry_ladder"]:
            step = live.rotate.attempt(config, rung)
            check = live.rotate.second_step(config, step)
            for role, spec in [("primary", step), ("second", check)]:
                requests.append(live.rotate_request(config, role, spec, b"test", "fake"))
        for name in live.READERS:
            requests.append(live.optimized_request(name, b"test", "fake"))
        requests.append(live.lite_request(b"test", "fake"))
        serialized = b"\n".join(r.data for r in requests)
        self.assertEqual(hashlib.sha256(serialized).hexdigest(),
                         "5790c2cfc1e2ab7fdd0d3970950b031a7fd57e16890a347b4116f60f067a6e86")
