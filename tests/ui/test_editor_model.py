import pytest


def test_cadence_field():
    from pywatts.ui.widgets.editor_model import EditError, EditorModel, default_steady

    m = EditorModel()
    path = m.add(default_steady())
    m.set_field(path, "cadence", "90")
    assert m.get(path).cadence == 90
    m.set_field(path, "cadence", "")
    assert m.get(path).cadence is None
    for bad in ("0", "301", "abc", "9.5"):
        with pytest.raises(EditError):
            m.set_field(path, "cadence", bad)


def test_hr_field():
    from pywatts.ui.widgets.editor_model import (
        EditError,
        EditorModel,
        default_ramp,
        default_repeat,
        default_sprint,
        default_steady,
        field_text,
        fields_of,
    )

    assert "hr" in fields_of(default_steady()) and "hr" in fields_of(default_ramp())
    assert "hr" not in fields_of(default_sprint()) and "hr" not in fields_of(default_repeat())
    m = EditorModel()
    path = m.add(default_ramp())
    m.set_field(path, "hr", " 145 ")
    assert m.get(path).hr == 145 and field_text(m.get(path), "hr") == "145"
    m.set_field(path, "hr", "")
    assert m.get(path).hr is None and field_text(m.get(path), "hr") == ""
    for bad in ("29", "251", "abc", "140.5"):
        with pytest.raises(EditError):
            m.set_field(path, "hr", bad)
    sprint = m.add(default_sprint())
    with pytest.raises(EditError):
        m.set_field(sprint, "hr", "140")
