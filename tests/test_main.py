from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from clubbot.__main__ import next_run

PARIS = ZoneInfo("Europe/Paris")


def test_next_run_later_today():
    now = datetime(2026, 10, 19, 5, 0, tzinfo=timezone.utc)  # 07:00 Paris
    assert next_run(now, "07:50", PARIS) == datetime(2026, 10, 19, 7, 50, tzinfo=PARIS)


def test_next_run_tomorrow_across_dst_change():
    now = datetime(2026, 10, 24, 6, 0, tzinfo=timezone.utc)  # samedi 08:00 Paris, passage à l'heure d'hiver la nuit
    target = next_run(now, "07:50", PARIS)
    assert target.astimezone(timezone.utc) == datetime(2026, 10, 25, 6, 50, tzinfo=timezone.utc)


def _setup(tmp_path):
    from clubbot.config import Account, Course, Settings
    settings = Settings(club_id="club", lock_file=tmp_path / "blocked.json")
    accounts = [
        Account("luc", "luc@example.org", "pw", [Course(3, "18:45", "AQUA POWER"), Course(0, "18:45", "AQUA POWER")],
                "https://ha.example.org/api/webhook/SECRET"),
        Account("marie", "marie@example.org", "pw", [Course(1, "19:00", "AQUA POWER")]),
    ]
    return settings, accounts


def test_describe_lists_courses_and_hides_webhook_id(tmp_path):
    from clubbot.__main__ import describe
    lines = describe(*_setup(tmp_path), None)
    text = "\n".join(lines)
    assert "Compte luc (luc@example.org), notification POST ha.example.org :" in lines
    assert lines.index("  - lundi 18:45 AQUA POWER") < lines.index("  - jeudi 18:45 AQUA POWER")
    assert "Compte marie (marie@example.org), pas de notification :" in lines
    assert "SECRET" not in text and "pw" not in text
    assert lines[-1] == "Résumé global : journal uniquement"


def test_upcoming(tmp_path):
    from clubbot.__main__ import upcoming
    settings, accounts = _setup(tmp_path)
    start = datetime(2026, 10, 19, 7, 50, tzinfo=PARIS)
    assert upcoming(settings, accounts, start) == "cours du lundi 02/11 → luc : AQUA POWER 18:45"
    start = datetime(2026, 10, 21, 7, 50, tzinfo=PARIS)
    assert upcoming(settings, accounts, start) == "cours du mercredi 04/11 → rien à réserver"


def test_test_notify_sends_fake_report_without_clubconnect(tmp_path, monkeypatch):
    import httpx

    from clubbot import __main__ as main_mod
    from clubbot import notify

    (tmp_path / "config.yaml").write_text(
        'club_id: "club"\ncommon_courses:\n  - { day: lundi, time: "18:45", name: "AQUA POWER" }\naccounts:\n  luc:\n',
        encoding="utf-8")
    (tmp_path / ".env").write_text(
        "ACCOUNT_LUC_EMAIL=luc@example.org\nACCOUNT_LUC_PASSWORD=pw\n"
        "ACCOUNT_LUC_WEBHOOK=https://ha.example.org/api/webhook/SECRET\n"
        "ACCOUNT_LUC_WHATSAPP_PHONE_NUMBER=+33612345678\n", encoding="utf-8")
    sent = []

    def handler(request):
        assert request.url.host == "ha.example.org", "aucune requête ailleurs que vers le webhook"
        sent.append(request)
        return httpx.Response(200)

    original = notify.WebhookNotifier.__init__
    monkeypatch.setattr(notify.WebhookNotifier, "__init__",
                        lambda self, url, method="POST", transport=None:
                        original(self, url, method, httpx.MockTransport(handler)))
    code = main_mod.main(["--config", str(tmp_path / "config.yaml"), "--env", str(tmp_path / ".env"),
                          "--test-notify", "--date", "2026-12-21"])
    assert code == 0
    assert len(sent) == 1
    import json
    body = json.loads(sent[0].content)
    assert body["account"] == "luc" and body["date"] == "2026-12-21"
    assert body["whatsapp_phone_number"] == "33612345678"
    assert body["outcomes"] == [{"course": "AQUA POWER lundi 18:45", "status": "réservé",
                                 "detail": "TEST, aucune réservation"}]
