from streamlit.testing.v1 import AppTest


def test_sample_app_loads_without_credentials(monkeypatch):
    for key in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "ALLOW_LIVE_UPLOADS"):
        monkeypatch.delenv(key, raising=False)
    app = AppTest.from_file("../final_model.py", default_timeout=20).run()
    assert not app.exception
    assert app.title[0].value == "Bill Analyzer"
    values = {metric.label: metric.value for metric in app.metric}
    assert values["Bills received"] == "3"
    assert values["Ready for export"] == "2"
    assert values["Needs review"] == "1"
    assert values["Ready total · AED"] == "525.00"
    app.selectbox[0].set_value(5).run()
    assert not app.exception
    assert any("Net total: AED 189.00" in str(item.value) for item in app.markdown)
    app.radio[0].set_value("Process my bills").run()
    assert not app.exception
    assert any("Live extraction is disabled" in item.value for item in app.warning)
