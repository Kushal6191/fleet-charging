"""Exercise dashboard controls through the Streamlit runtime."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app/dashboard.py"


def test_risk_filter_and_highlight() -> None:
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not app.exception
    assert [m.value for m in app.metric] == ["87.5%", "$202.53", "170.1 kW", "5"]
    assert len(app.get("plotly_chart")) == 2
    assert len(app.dataframe[0].value) == 40
    next(box for box in app.selectbox if box.label == "Highlight van").select("VAN-04")
    app.checkbox[0].check().run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 5


def test_policy_and_outage_controls() -> None:
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    app.radio[0].set_value("Immediate")
    app.sidebar.selectbox[0].select("DC outage")
    app.select_slider[0].set_value(10)
    app.select_slider[1].set_value(144)
    app.run()
    assert not app.exception
    assert "offline" in app.info[0].value
    assert app.metric[2].value == "144 kW"
    assert len(app.dataframe[0].value) == 40
