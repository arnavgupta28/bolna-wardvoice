import bolna


def test_family_agent_has_no_tools_and_uses_its_language():
    body = bolna.family_agent("hi")
    tools = body["agent_config"]["tasks"][0]["tools_config"]
    assert "api_tools" not in tools
    assert tools["transcriber"]["provider"] == "sarvam" and tools["transcriber"]["language"] == "hi"
    assert tools["synthesizer"]["provider_config"]["language"] == "hi"
    assert "{family_context}" in body["agent_prompts"]["task_1"]["system_prompt"]


def test_doctor_agent_tools_point_at_public_url_with_secret():
    body = bolna.doctor_agent("https://example.test/", "s3cret")
    api = body["agent_config"]["tasks"][0]["tools_config"]["api_tools"]
    assert {t["name"] for t in api["tools"]} == set(bolna.TOOLS)
    p = api["tools_params"]["record_vitals"]
    assert p["url"] == "https://example.test/tools/record_vitals"
    assert p["api_token"] == "Bearer s3cret"
    assert p["param"]["spo2"] == "%(spo2)s"


def test_coerce_args_turns_strings_into_values():
    out = bolna.coerce_args("record_vitals", {"hr": "88", "spo2": "96.0", "bp_sys": "null", "pain": ""})
    assert out["hr"] == 88.0 and out["spo2"] == 96.0 and out["bp_sys"] is None and out["pain"] is None
    assert bolna.coerce_args("confirm_identity", {"confirmed": "True"}) == {"confirmed": True}
    assert bolna.coerce_args("read_back", {"scope": "all"}) == {}
