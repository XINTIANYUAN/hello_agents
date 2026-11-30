"""离线验证原生工具响应边界；所有 HTTP 响应均为测试替身。"""

import json
import unittest

from Demo import Decision
from local_model import LocalModel, ModelError


class StubResponse:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class StubSession:
    def __init__(self, body):
        self.body = body
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return StubResponse(self.body)


def tool_call(arguments, name="submit_result"):
    return {"function": {"name": name, "arguments": arguments}}


def response_with(*calls):
    return {"message": {"tool_calls": list(calls)}}


class LocalModelBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.arguments = {"action": "accept", "candidate_id": "detour", "reason": "检查通过。"}

    def invoke(self, body):
        model = LocalModel(model="unit-test-model", base_url="http://127.0.0.1:9")
        model.session.close()
        session = StubSession(body)
        model.session = session
        result = model.structured("离线测试", {"allowed_actions": []}, Decision)
        return result, session

    def assert_rejected(self, body):
        with self.assertRaises(ModelError) as caught:
            self.invoke(body)
        # 公开错误必须经过统一边界，不能泄露原始返回内容。
        self.assertIn("模型调用或 JSON 校验失败", str(caught.exception))
        return str(caught.exception)

    def test_null_or_nonobject_message_becomes_model_error(self):
        for body in ({"message": None}, {"message": []}, {"message": "private-response"},
                     {}, [], None):
            with self.subTest(body=body):
                error = self.assert_rejected(body)
                self.assertNotIn("private-response", error)

    def test_malformed_tool_call_containers_are_rejected(self):
        for calls in (None, {}, "submit_result", [None], ["submit_result"],
                      [{"function": None}], [{"function": []}], [{}]):
            with self.subTest(calls=calls):
                self.assert_rejected({"message": {"tool_calls": calls}})

    def test_missing_or_multiple_tool_calls_are_rejected(self):
        for body in ({"message": {}}, response_with(),
                     response_with(tool_call(self.arguments), tool_call(self.arguments))):
            with self.subTest(body=body):
                self.assert_rejected(body)

    def test_unknown_tool_name_is_rejected(self):
        self.assert_rejected(response_with(tool_call(self.arguments, name="execute_shell")))

    def test_arguments_cannot_override_action_or_add_fields(self):
        invalid = [
            {**self.arguments, "action": "execute_shell"},
            {**self.arguments, "shell": "private-command"},
            {"action": "accept", "reason": "缺少 candidate_id"},
            {**self.arguments, "reason": ""},
            None,
            "private-invalid-json",
        ]
        for arguments in invalid:
            with self.subTest(arguments=arguments):
                error = self.assert_rejected(response_with(tool_call(arguments)))
                self.assertNotIn("private-command", error)
                self.assertNotIn("private-invalid-json", error)

    def test_missing_arguments_are_rejected(self):
        self.assert_rejected(response_with({"function": {"name": "submit_result"}}))

    def test_valid_native_call_uses_schema_and_returns_metadata(self):
        for arguments in (self.arguments, json.dumps(self.arguments, ensure_ascii=False)):
            with self.subTest(arguments=arguments):
                body = response_with(tool_call(arguments))
                body.update(model="unit-test-response-model", prompt_eval_count=12,
                            eval_count=7, done_reason="stop")
                (parsed, metadata), session = self.invoke(body)
                self.assertEqual(parsed, self.arguments)
                self.assertEqual(metadata["model"], "unit-test-response-model")
                self.assertEqual(metadata["provider"], "local_ollama")
                self.assertEqual(metadata["output_protocol"], "native_tool_call_and_pydantic_validation")
                self.assertEqual(metadata["prompt_eval_count"], 12)
                self.assertEqual(metadata["eval_count"], 7)
                self.assertGreaterEqual(metadata["elapsed_seconds"], 0)
                self.assertEqual(len(session.calls), 1)
                url, request = session.calls[0]
                self.assertEqual(url, "http://127.0.0.1:9/api/chat")
                submitted = request["json"]["tools"][0]["function"]
                self.assertEqual(submitted["name"], "submit_result")
                self.assertEqual(submitted["parameters"], Decision.model_json_schema())


if __name__ == "__main__":
    unittest.main()
