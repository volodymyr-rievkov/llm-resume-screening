import json
from pathlib import Path

from scripts import export_openapi

COMMITTED_SCHEMA = Path(__file__).parents[3] / "openapi.json"


def test_writes_the_openapi_document_as_indented_utf8_json(tmp_path):
    output = tmp_path / "openapi.json"

    export_openapi.main([str(output)])

    text = output.read_text(encoding="utf-8")
    document = json.loads(text)
    assert "/api/sessions/{session_id}" in document["paths"]
    assert text.startswith('{\n  "openapi"')


def test_does_not_read_the_env_file(tmp_path, monkeypatch, mocker):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("EXTRACTION_LLM_MODEL", raising=False)
    Path(".env").write_text("EXTRACTION_LLM_MODEL=from-the-env-file\n", encoding="utf-8")
    create_app = mocker.spy(export_openapi, "create_app")

    export_openapi.main(["openapi.json"])

    settings = create_app.call_args.args[0]
    assert settings.extraction_llm_model != "from-the-env-file"


def test_committed_schema_is_up_to_date(tmp_path):
    output = tmp_path / "openapi.json"

    export_openapi.main([str(output)])

    current = output.read_text(encoding="utf-8")
    assert COMMITTED_SCHEMA.read_text(encoding="utf-8") == current, "run `make api-schema` and commit openapi.json"
