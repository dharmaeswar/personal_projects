from mfe.components import ComponentSpec, validate_instance


def _button():
    return ComponentSpec(
        name="PayButton",
        props={"label": "string", "aria-label": "string", "disabled": "boolean"},
        required=["label"],
        role="button",
        icon_only=True,
    )


def test_valid_instance_passes():
    assert validate_instance(_button(), {"label": "Pay", "aria-label": "Pay invoice"}) == []


def test_missing_required_prop():
    errors = validate_instance(_button(), {"aria-label": "Pay"})
    assert any("missing required prop 'label'" in e for e in errors)


def test_wrong_prop_type():
    errors = validate_instance(
        _button(), {"label": "Pay", "aria-label": "Pay", "disabled": "yes"}
    )
    assert any("must be boolean" in e for e in errors)


def test_unknown_prop():
    errors = validate_instance(_button(), {"label": "Pay", "aria-label": "x", "color": "red"})
    assert any("unknown prop 'color'" in e for e in errors)


def test_icon_only_button_needs_aria_label():
    errors = validate_instance(_button(), {"label": "Pay"})
    assert any("aria-label" in e for e in errors)


def test_image_needs_alt_text():
    spec = ComponentSpec(name="Logo", props={"alt": "string", "src": "string"},
                         required=["src"], role="img")
    errors = validate_instance(spec, {"src": "/logo.png"})
    assert any("alt text" in e for e in errors)


def test_interactive_must_stay_in_tab_order():
    spec = ComponentSpec(name="MenuLink", props={"href": "string", "tabIndex": "number"},
                         required=["href"], role="link")
    errors = validate_instance(spec, {"href": "/home", "tabIndex": -1})
    assert any("tab order" in e for e in errors)


def test_number_rejects_bool():
    spec = ComponentSpec(name="Counter", props={"count": "number"}, required=["count"])
    errors = validate_instance(spec, {"count": True})
    assert any("must be number" in e for e in errors)


def test_spec_with_undeclared_required_prop():
    spec = ComponentSpec(name="Broken", props={}, required=["label"])
    assert any("not declared" in e for e in spec.validate_spec())


def test_spec_with_unknown_prop_type():
    spec = ComponentSpec(name="Broken", props={"x": "date"})
    assert any("unknown type" in e for e in spec.validate_spec())
