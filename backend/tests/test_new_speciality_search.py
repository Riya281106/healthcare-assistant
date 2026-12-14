from app.services.agents import care_navigator as nav


def test_new_speciality_at_same_pin_searches_again(monkeypatch):
    state = {"stage": "results", "specialty": "general", "pin": "400093",
             "facilities": [{"n": 1, "name": "Old General Hospital"}]}
    searched = []
    monkeypatch.setattr(nav, "load_care_state", lambda user_id: state)
    monkeypatch.setattr(nav, "save_care_state", lambda user_id, new: None)
    monkeypatch.setattr(nav, "_run_search", lambda user_id, st, spec, pin, *a, **k:
                        searched.append((spec, pin)) or {"response": "new"})

    nav.handle("book appoitment for nearest eye hospital 400093", "u1")

    assert searched == [("eye", "400093")]
