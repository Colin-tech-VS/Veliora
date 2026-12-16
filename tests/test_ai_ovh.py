"""Assistant IA : OVHcloud AI Endpoints par défaut, modèle de secours, données fiables."""

from __future__ import annotations

import unittest
from unittest import mock

import requests


class _Resp:
    def __init__(self, status=200, lines=(), text="", fail_after=None):
        self.status_code = status
        self.ok = 200 <= status < 300
        self._lines = list(lines)
        self.text = text
        self._fail_after = fail_after
        self.closed = False

    def iter_lines(self, decode_unicode=True):
        for i, line in enumerate(self._lines):
            if self._fail_after is not None and i >= self._fail_after:
                raise requests.ConnectionError("coupure")
            yield line

    def close(self):
        self.closed = True


def _sse(*pieces, finish=True):
    out = ['data: {"choices":[{"delta":{"content":"%s"}}]}' % p for p in pieces]
    if finish:
        out.append("data: [DONE]")
    return out


class OvhProviderTests(unittest.TestCase):
    def _provider(self):
        from crm.ai.providers import openai_compat as oc

        with mock.patch.object(oc, "AI_MODEL", ""), mock.patch.object(oc, "AI_BASE_URL", ""), \
                mock.patch.object(oc, "AI_FALLBACK_MODEL", ""):
            return oc.OpenAICompatProvider("ovh")

    def _run(self, responses):
        from crm.ai.providers import openai_compat as oc

        calls = []

        def fake_post(url, **kw):
            calls.append((url, kw["json"]["model"]))
            r = responses[len(calls) - 1]
            if isinstance(r, Exception):
                raise r
            return r

        p = self._provider()
        with mock.patch.object(oc, "AI_API_KEY", "cle-test"), mock.patch.object(oc.requests, "post", fake_post):
            text = "".join((c.get("message") or {}).get("content") or "" for c in p.chat_stream([{"role": "user", "content": "x"}]))
        return text, calls

    def test_default_provider_is_ovh(self):
        from crm.ai import config
        from crm.ai.providers import OPENAI_COMPAT_PROVIDERS

        self.assertEqual(config.DEFAULT_AI_PROVIDER, "ovh")
        self.assertIn("ovh", OPENAI_COMPAT_PROVIDERS)
        p = self._provider()
        self.assertEqual(p._base_url, "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1")
        self.assertEqual(p._default_model, "Mistral-Small-3.2-24B-Instruct-2506")
        self.assertEqual(p._fallback_model, "Meta-Llama-3_3-70B-Instruct")

    def test_stream_text(self):
        text, calls = self._run([_Resp(lines=_sse("Bon", "jour"))])
        self.assertEqual(text, "Bonjour")
        self.assertEqual(calls[0][0], "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions")

    def test_stream_is_read_as_utf8(self):
        r = _Resp(lines=_sse("ok"))
        r.encoding = "ISO-8859-1"
        self._run([r])
        self.assertEqual(r.encoding, "utf-8")

    def test_reasoning_draft_not_shown(self):
        lines = ['data: {"choices":[{"delta":{"reasoning_content":"brouillon"}}]}'] + _sse("Réponse")
        text, _ = self._run([_Resp(lines=lines)])
        self.assertEqual(text, "Réponse")

    def test_fallback_when_model_saturated_or_down(self):
        for status in (429, 503, 404):
            text, calls = self._run([_Resp(status=status), _Resp(lines=_sse("ok"))])
            self.assertEqual(text, "ok")
            self.assertEqual([m for _, m in calls], ["Mistral-Small-3.2-24B-Instruct-2506", "Meta-Llama-3_3-70B-Instruct"])

    def test_fallback_when_unreachable(self):
        text, calls = self._run([requests.ConnectionError("réseau"), _Resp(lines=_sse("ok"))])
        self.assertEqual(text, "ok")
        self.assertEqual(len(calls), 2)

    def test_no_fallback_once_text_was_shown(self):
        from crm.ai.providers.base import AIProviderError

        with self.assertRaises(AIProviderError):
            self._run([_Resp(lines=_sse("début", "suite", finish=False), fail_after=1), _Resp(lines=_sse("autre"))])

    def test_bad_key_is_not_retried(self):
        from crm.ai.providers.base import AIProviderError

        with self.assertRaises(AIProviderError) as ctx:
            self._run([_Resp(status=401), _Resp(lines=_sse("ok"))])
        self.assertIn("AI_API_KEY", str(ctx.exception))

    def test_both_models_down_gives_clear_error(self):
        from crm.ai.providers.base import AIProviderError

        with self.assertRaises(AIProviderError):
            self._run([_Resp(status=503), _Resp(status=503)])

    def test_missing_key(self):
        from crm.ai.providers import openai_compat as oc
        from crm.ai.providers.base import AIProviderError

        p = self._provider()
        with mock.patch.object(oc, "AI_API_KEY", ""):
            self.assertFalse(p.health()["ok"])
            with self.assertRaises(AIProviderError):
                list(p.chat_stream([{"role": "user", "content": "x"}]))


class LeadFactsTests(unittest.TestCase):
    def test_index_line_has_verifiable_facts(self):
        from crm.ai.context import _lead_index_line

        line = _lead_index_line({
            "id": 7, "listing_title": "Maison 5 pièces", "city": "Chaville", "price": 795000,
            "surface": 118, "type": "particulier", "phone": "0611223344", "dvf_delta_pct": 14.3,
            "mandate_score": 87,
        })
        for part in ("#7", "Chaville", "795 000 €", "118 m²", "6 737 €/m²", "particulier", "tél. oui", "marché +14 %", "SM87"):
            self.assertIn(part, line)

    def test_no_price_per_m2_without_data_or_for_rent(self):
        from crm.ai.context import _lead_index_line

        self.assertNotIn("€/m²", _lead_index_line({"id": 1, "price": 300000}))
        self.assertNotIn("€/m²", _lead_index_line({"id": 2, "price": 890, "surface": 38, "transaction_type": "location"}))
        self.assertIn("tél. non", _lead_index_line({"id": 3}))

    def test_prompt_forbids_inventing(self):
        from crm.ai import context

        with mock.patch.object(context, "get_leads", return_value=[]), \
                mock.patch.object(context, "list_property_clients", return_value=[]), \
                mock.patch.object(context, "get_activities", return_value=[]), \
                mock.patch.object(context, "list_memories", return_value=[]), \
                mock.patch.object(context, "get_stats", return_value={}), \
                mock.patch.object(context, "get_agency_settings", return_value={}), \
                mock.patch.object(context, "get_agency_name", return_value="Agence Test"):
            prompt = context.build_system_prompt("ag-1")
        self.assertIn("tu n'inventes jamais", prompt)
        self.assertIn("Accueil", prompt)


if __name__ == "__main__":
    unittest.main()
